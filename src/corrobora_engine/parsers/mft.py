"""Parser for the NTFS Master File Table (``$MFT``).

Compares the *created* time in ``$STANDARD_INFORMATION`` with the one in each
``$FILE_NAME`` attribute and returns the files where they differ. It reports a
difference. It draws no conclusion about why the two differ.

A disk can have far more differences than can be listed. Files are therefore
grouped into bursts: differing files whose $FILE_NAME created times follow each
other without a longer pause. Those from the smallest bursts are listed first.
That is an order for reading, not a measure of suspicion.

Offsets are relative to the ``$MFT`` file, which can be fragmented on disk.

Layout used, little-endian (all other parts are ignored):

    Record header
        0   4  "FILE", or "BAAD" if Windows found the record damaged
        4   2  offset of the update sequence array ("fix-up")
        6   2  number of entries in it: one check value, then one per 512 bytes
        16  2  sequence number
        20  2  offset of the first attribute
        22  2  flags: 1 = in use, 2 = directory
        24  4  bytes used in the record
        28  4  bytes allocated to the record
        32  8  base record: 6 bytes number, 2 bytes sequence; 0 = this is a base record
        44  4  record number, only if the fix-up array starts at 48 or later

    Attribute header
        0   4  type; 0xFFFFFFFF ends the list
        4   4  length
        8   1  0 = the content is in the record
        16  4  content length
        20  2  content offset

    $STANDARD_INFORMATION (type 0x10): created, modified, record changed, accessed
    $FILE_NAME (type 0x30): parent reference, the same four times,
        64  1  name length in characters
        65  1  namespace: 0 POSIX, 1 Win32, 2 DOS, 3 Win32 and DOS
        66  n  name, UTF-16LE
"""

from __future__ import annotations

import struct
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from corrobora_engine.models import (
    Availability,
    Burst,
    Bursts,
    Field,
    Issue,
    OffsetReference,
    ParseOutcome,
    Provenance,
    Record,
    RecoveryStatus,
    Severity,
)
from corrobora_engine.parsers.base import ArtifactParser
from corrobora_engine.provenance import SourceFile
from corrobora_engine.utilities.errors import EngineError, ExitCode
from corrobora_engine.utilities.limits import Limits
from corrobora_engine.utilities.options import Options
from corrobora_engine.utilities.timestamps import filetime_to_timestamp

SECTOR = 512
# FAT and ZIP store times in steps of two seconds.
TOLERANCE_TICKS = 2 * 10_000_000
_MAX_ISSUES_PER_CODE = 50
_MAX_PATH_DEPTH = 256
_MAX_BURSTS = 5_000
_READ_BYTES = 4 * 1024 * 1024
_ROOT = 5
_HEADER_BYTES = 48

_STANDARD_INFORMATION = 0x10
_ATTRIBUTE_LIST = 0x20
_FILE_NAME = 0x30
_END = 0xFFFFFFFF
_DOS_NAMESPACE = 2
_NAMESPACES = {0: "POSIX", 1: "Win32", 2: "DOS", 3: "Win32 and DOS"}
_TIMES = ("created", "modified", "record_changed", "accessed")

_U16 = struct.Struct("<H")
_U32 = struct.Struct("<I")
_U64 = struct.Struct("<Q")


class _Damaged(Exception):
    """A record that cannot be read reliably. Carries an issue code and message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class _FileName:
    record: int  # where the attribute is stored: the base or an extension record
    offset: int  # of the attribute content in that record
    parent: int
    parent_sequence: int
    times: tuple[int, int, int, int]
    namespace: int
    raw_name: bytes
    data: bytes  # the record it is stored in, after fix-up

    @property
    def name(self) -> str | None:
        try:
            return self.raw_name.decode("utf-16-le")
        except UnicodeDecodeError:
            return None


@dataclass
class _Entry:
    number: int
    sequence: int
    flags: int
    base: int
    data: bytes  # after fix-up
    stored_number: int | None
    standard: tuple[int, tuple[int, int, int, int]] | None = None
    names: list[_FileName] = field(default_factory=list)
    has_attribute_list: bool = False
    problems: list[tuple[str, str]] = field(default_factory=list)

    @property
    def in_use(self) -> bool:
        return bool(self.flags & 1)


def _decode(number: int, raw: bytes) -> _Entry | None:
    """Read one record. None means that the slot was never used."""
    signature = raw[:4]
    if signature != b"FILE":
        if signature == b"BAAD":
            raise _Damaged("mft_record_marked_bad", "The record is marked BAAD.")
        if not any(raw):
            return None
        raise _Damaged("mft_record_signature", "The record has no FILE signature.")

    array, count = struct.unpack_from("<HH", raw, 4)
    sectors = len(raw) // SECTOR
    if count != sectors + 1 or array < 42 or array % 2 or array + 2 * count > SECTOR - 2:
        raise _Damaged("mft_record_fixup_invalid", "The fix-up array is not valid.")
    data = bytearray(raw)
    check = raw[array : array + 2]
    for sector in range(sectors):
        end = (sector + 1) * SECTOR
        if raw[end - 2 : end] != check:
            raise _Damaged("mft_record_torn", "A sector does not carry the record's check value.")
        stored = array + 2 * (sector + 1)
        data[end - 2 : end] = raw[stored : stored + 2]

    first, flags, used, _allocated, base = struct.unpack_from("<HHIIQ", data, 20)
    entry = _Entry(
        number=number,
        sequence=_U16.unpack_from(data, 16)[0],
        flags=flags,
        base=base,
        data=bytes(data),
        stored_number=_U32.unpack_from(data, 44)[0] if array >= _HEADER_BYTES else None,
    )
    if not array + 2 * count <= first < used <= len(raw):
        raise _Damaged("mft_record_header_invalid", "The record header has impossible sizes.")
    _walk(entry, first, used)
    return entry


def _walk(entry: _Entry, offset: int, used: int) -> None:
    data = entry.data
    while True:
        if offset + 4 > used:
            entry.problems.append(("mft_attributes_unterminated", "The attribute list has no end."))
            return
        (kind,) = _U32.unpack_from(data, offset)
        if kind == _END:
            return
        length = _U32.unpack_from(data, offset + 4)[0] if offset + 8 <= used else 0
        if length < 24 or length % 8 or offset + length > used:
            entry.problems.append(
                ("mft_attribute_length_invalid", "An attribute has an impossible length.")
            )
            return
        if kind == _ATTRIBUTE_LIST:
            entry.has_attribute_list = True
        elif kind in (_STANDARD_INFORMATION, _FILE_NAME):
            _content(entry, kind, offset, length)
        offset += length


def _content(entry: _Entry, kind: int, offset: int, length: int) -> None:
    data = entry.data
    size, relative = struct.unpack_from("<IH", data, offset + 16)
    start = offset + relative
    label = "$STANDARD_INFORMATION" if kind == _STANDARD_INFORMATION else "$FILE_NAME"
    smallest = 32 if kind == _STANDARD_INFORMATION else 66
    valid = data[offset + 8] == 0 and relative >= 24 and size >= smallest
    if not valid or relative + size > length:
        entry.problems.append(("mft_attribute_invalid", f"A {label} attribute is not valid."))
        return
    if kind == _STANDARD_INFORMATION:
        if entry.standard is None:
            entry.standard = (start, struct.unpack_from("<4Q", data, start))
        else:
            entry.problems.append(("mft_attribute_invalid", f"A second {label} was ignored."))
        return
    characters, namespace = data[start + 64], data[start + 65]
    if 66 + 2 * characters > size or characters == 0:
        entry.problems.append(("mft_attribute_invalid", f"A {label} attribute is not valid."))
        return
    parent = _U64.unpack_from(data, start)[0]
    entry.names.append(
        _FileName(
            record=entry.number,
            offset=start,
            parent=parent & 0xFFFFFFFFFFFF,
            parent_sequence=parent >> 48,
            times=struct.unpack_from("<4Q", data, start + 8),
            namespace=namespace,
            raw_name=data[start + 66 : start + 66 + 2 * characters],
            data=data,
        )
    )


def _same_file(sequence: int, in_use: bool, referenced: int) -> bool:
    """Whether a reference still means this record.

    NTFS raises the sequence number when it frees a record, so a reference to a
    deleted file is one behind.
    """
    return sequence == referenced or (not in_use and sequence == (referenced + 1) & 0xFFFF)


class _Issues:
    """Reports the first problems of each kind one by one, and counts the rest."""

    def __init__(self, outcome: ParseOutcome) -> None:
        self._outcome = outcome
        self._seen: Counter[tuple[str, Severity]] = Counter()

    def add(
        self, severity: Severity, code: str, message: str, offset: int, length: int, number: int
    ) -> None:
        self._seen[code, severity] += 1
        if self._seen[code, severity] <= _MAX_ISSUES_PER_CODE:
            self._outcome.issues.append(
                Issue(
                    severity,
                    code,
                    f"MFT record {number}: {message}",
                    byte_offset=offset,
                    byte_length=length,
                )
            )

    def finish(self) -> None:
        for (code, severity), count in sorted(self._seen.items()):
            if count > _MAX_ISSUES_PER_CODE:
                self._outcome.issues.append(
                    Issue(
                        severity,
                        code,
                        f"{count} records in total have this problem. "
                        f"Only the first {_MAX_ISSUES_PER_CODE} are listed one by one.",
                    )
                )


class _Table:
    """Random and sequential access to the records of one ``$MFT``."""

    def __init__(self, source: SourceFile, record_size: int) -> None:
        self.source = source
        self.record_size = record_size
        self.total = source.size // record_size
        # (base number, base sequence) -> numbers of its extension records
        self.extensions: dict[tuple[int, int], list[int]] = {}
        self._folders: dict[int, tuple[int, bool, _FileName | None] | None] = {}

    def raw_records(self) -> Iterator[tuple[int, bytes]]:
        size = self.record_size
        step = _READ_BYTES // size
        for first in range(0, self.total, step):
            count = min(step, self.total - first)
            block = self.source.read_at(first * size, count * size)
            for index in range(count):
                yield first + index, block[index * size : (index + 1) * size]

    def index_extensions(self) -> None:
        for number, raw in self.raw_records():
            if raw[:4] == b"FILE":
                (base,) = _U64.unpack_from(raw, 32)
                if base:
                    key = (base & 0xFFFFFFFFFFFF, base >> 48)
                    self.extensions.setdefault(key, []).append(number)

    def read(self, number: int) -> bytes:
        return self.source.read_at(number * self.record_size, self.record_size)

    def extension_numbers(self, entry: _Entry) -> list[int]:
        numbers = self.extensions.get((entry.number, entry.sequence), [])
        if not numbers and not entry.in_use:
            numbers = self.extensions.get((entry.number, (entry.sequence - 1) & 0xFFFF), [])
        return numbers

    def merge_extensions(self, entry: _Entry) -> None:
        """Add the attributes that are stored in other records."""
        for number in self.extension_numbers(entry):
            try:
                extension = _decode(number, self.read(number))
            except _Damaged:
                # The damage itself is reported when that record's turn comes.
                entry.problems.append(
                    (
                        "mft_extension_damaged",
                        f"Its continuation in record {number} is damaged. Names can be missing.",
                    )
                )
                continue
            if extension is None:
                continue
            entry.names += extension.names
            if extension.problems:
                # Reported with their position when that record's turn comes.
                entry.problems.append(
                    (
                        "mft_extension_damaged",
                        f"Its continuation in record {number} is partly damaged. "
                        "Names can be missing.",
                    )
                )

    def path(self, name: _FileName) -> tuple[str, str]:
        """Build the full path from the parent records, and say how reliable it is."""
        parts = [_printable(name)]
        number, sequence = name.parent, name.parent_sequence
        seen: set[int] = set()
        note = ""
        while number != _ROOT:
            folder = self._folder(number)
            if folder is None:
                note = f"Parent record {number} cannot be read."
            elif not _same_file(folder[0], folder[1], sequence):
                note = f"Parent record {number} now belongs to another file."
            elif folder[2] is None:
                note = f"Parent record {number} has no name."
            elif not folder[3]:
                # The sequence number alone cannot tell: a file can have reused the record.
                note = f"Parent record {number} is not a folder."
            elif number in seen or len(seen) >= _MAX_PATH_DEPTH:
                note = "The parent records form a loop."
            if note or folder is None or folder[2] is None:
                parts.append("(unknown)")
                break
            seen.add(number)
            parts.append(_printable(folder[2]))
            number, sequence = folder[2].parent, folder[2].parent_sequence
        return "/" + "/".join(reversed(parts)), note

    def _folder(self, number: int) -> tuple[int, bool, _FileName | None, bool] | None:
        if number not in self._folders:
            found = None
            if number < self.total:
                try:
                    entry = _decode(number, self.read(number))
                except _Damaged:
                    entry = None
                if entry is not None:
                    self.merge_extensions(entry)
                    names = _preferred(entry.names)
                    # Without the record bytes: a disk can have very many folders.
                    name = replace(names[0], data=b"") if names else None
                    found = (entry.sequence, entry.in_use, name, bool(entry.flags & 2))
            self._folders[number] = found
        return self._folders[number]


def _printable(name: _FileName) -> str:
    return "(name not decodable)" if name.name is None else name.name


def _preferred(names: list[_FileName]) -> list[_FileName]:
    """Leave out the short DOS names, unless there is nothing else."""
    long_names = [item for item in names if item.namespace != _DOS_NAMESPACE]
    return long_names or names


@dataclass(frozen=True)
class _Difference:
    """A file that differs, kept small: a disk can have very many."""

    number: int
    created: int  # the earliest $FILE_NAME created time among the names that differ
    names: int


@dataclass
class _Group:
    files: list[_Difference]
    listed: int = 0

    @property
    def first(self) -> int:
        return self.files[0].created

    @property
    def last(self) -> int:
        return self.files[-1].created


def _group(found: list[_Difference], gap_ticks: int) -> list[_Group]:
    """Start a new group wherever the pause to the next file is longer than the gap."""
    groups: list[_Group] = []
    for item in sorted(found, key=lambda item: (item.created, item.number)):
        if groups and item.created - groups[-1].last <= gap_ticks:
            groups[-1].files.append(item)
        else:
            groups.append(_Group([item]))
    return groups


def _bursts(groups: list[_Group]) -> Bursts:
    """Largest first, because those are the ones that are not listed in full."""
    ordered = sorted(groups, key=lambda group: (-len(group.files), group.first))
    omitted = ordered[_MAX_BURSTS:]
    return Bursts(
        entries=tuple(
            Burst(
                first=filetime_to_timestamp(group.first),
                last=filetime_to_timestamp(group.last),
                files=len(group.files),
                listed=group.listed,
            )
            for group in ordered[:_MAX_BURSTS]
        ),
        bursts_omitted=len(omitted),
        files_omitted=sum(len(group.files) for group in omitted),
    )


def _names_that_differ(entry: _Entry) -> list[_FileName]:
    created = entry.standard[1][0] if entry.standard else 0
    return [
        item
        for item in _preferred(entry.names)
        if created and item.times[0] and abs(created - item.times[0]) > TOLERANCE_TICKS
    ]


def _difference_text(ticks: int) -> str:
    """Describe standard-information time minus file-name time."""
    seconds, fraction = divmod(abs(ticks), 10_000_000)
    days, seconds = divmod(seconds, 86_400)
    clock = f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}.{fraction:07d}"
    direction = "earlier" if ticks < 0 else "later"
    return f"$STANDARD_INFORMATION is {direction} by {days} days {clock}"


class MftParser(ArtifactParser):
    name = "ntfs-mft"
    version = "1.1.2"
    artifact_type = "ntfs_mft_created_time_difference"
    description = (
        "NTFS $MFT: files whose created time differs between $STANDARD_INFORMATION and $FILE_NAME."
    )
    file_patterns = ("$MFT",)
    synthetic = False
    uses_options = True
    limitations = (
        "A difference is an observation, not a sign of manipulation. Extracting archives, "
        "installers, and copy or synchronisation tools also cause it.",
        "Only the created times are compared, with a tolerance of 2 seconds. Windows rarely "
        "updates the other $FILE_NAME times, so a difference there is normal.",
        "No difference does not show that a time is genuine. Both times can be changed.",
        "Offsets are relative to the $MFT file, not to the disk or image.",
        "For a deleted file, a record can hold values from before or after the deletion.",
        "Bursts are calculated from the $FILE_NAME created times, which can also be changed or "
        "carried over. The longest pause within a burst is a setting, not a property of NTFS.",
        "The order of the results is an order for reading, not a measure of suspicion. A changed "
        "file can be part of a large burst.",
        "$MFT records are read as they are. $LogFile and $UsnJrnl are not used.",
    )

    def matches(self, source: SourceFile) -> bool:
        return self._record_size(source) is not None

    @staticmethod
    def _record_size(source: SourceFile) -> int | None:
        """Record 0 describes the ``$MFT`` itself and gives the record size."""
        header = source.read_at(0, _HEADER_BYTES)
        if len(header) < _HEADER_BYTES or header[:4] != b"FILE":
            return None
        (count,) = _U16.unpack_from(header, 6)
        (size,) = _U32.unpack_from(header, 28)
        (base,) = _U64.unpack_from(header, 32)
        if size not in (1024, 2048, 4096) or count != size // SECTOR + 1 or base:
            return None
        return size

    def parse(self, source: SourceFile, limits: Limits, options: Options) -> ParseOutcome:
        record_size = self._record_size(source)
        if record_size is None:
            raise EngineError(
                "unsupported_format",
                "The input is not an $MFT, or its first record is damaged.",
                ExitCode.INPUT_ERROR,
            )
        if record_size > limits.max_record_bytes:
            raise EngineError(
                "record_too_large",
                f"Records of {record_size} bytes exceed the {limits.max_record_bytes}-byte limit.",
                ExitCode.LIMIT_EXCEEDED,
            )

        table = _Table(source, record_size)
        table.index_extensions()
        outcome = ParseOutcome()
        issues = _Issues(outcome)
        counts: Counter[str] = Counter()
        found: list[_Difference] = []
        for number, raw in table.raw_records():
            result = self._examine(table, number, raw, issues, found)
            if result is not None:
                counts[result] += 1
        groups = _group(found, options.burst_gap_seconds * 10_000_000)
        left_out = self._list(table, groups, limits, options, outcome, counts)

        issues.finish()
        rest = source.size % record_size
        outcome.bytes_not_parsed = rest + counts["damaged"] * record_size
        if rest:
            outcome.issues.append(
                Issue(
                    Severity.ERROR,
                    "mft_truncated",
                    f"The last {rest} bytes are not a whole record and were not parsed.",
                    byte_offset=source.size - rest,
                    byte_length=rest,
                )
            )
        if left_out:
            outcome.issues.append(
                Issue(
                    Severity.ERROR,
                    "record_limit_reached",
                    f"{counts['over_limit']} more files differ but were left out, because of the "
                    f"limit of {limits.max_records} results. {left_out}",
                )
            )
        outcome.bursts = _bursts(groups)
        if outcome.bursts.bursts_omitted:
            outcome.issues.append(
                Issue(
                    Severity.ERROR,
                    "burst_limit_reached",
                    f"The {outcome.bursts.bursts_omitted} smallest bursts, with "
                    f"{outcome.bursts.files_omitted} files, have no burst entry, because of the "
                    f"limit of {_MAX_BURSTS} entries.",
                )
            )
        outcome.records_examined = table.total
        outcome.records_by_result = [(name, counts[name]) for name in _RESULTS]
        return outcome

    def _examine(
        self,
        table: _Table,
        number: int,
        raw: bytes,
        issues: _Issues,
        found: list[_Difference],
    ) -> str | None:
        """Return the category the record is counted in. None: it differs, see ``found``."""
        size = table.record_size
        offset = number * size
        try:
            entry = _decode(number, raw)
        except _Damaged as error:
            issues.add(Severity.ERROR, error.code, error.message, offset, size, number)
            return "damaged"
        if entry is None:
            return "never_used"
        if not entry.base:
            table.merge_extensions(entry)
        for code, message in entry.problems:
            issues.add(Severity.ERROR, code, message, offset, size, number)
        if entry.base:
            # Its attributes are read together with the base record.
            return "extension_record"

        if entry.standard is None:
            return "no_standard_information"
        if not entry.names:
            if entry.has_attribute_list and entry.in_use:
                issues.add(
                    Severity.WARNING,
                    "mft_name_not_found",
                    "The attributes are spread over several records and no name was found.",
                    offset,
                    size,
                    number,
                )
            return "no_file_name"

        created = entry.standard[1][0]
        names = [item for item in _preferred(entry.names) if created and item.times[0]]
        if not names:
            return "created_time_not_set"
        differing = _names_that_differ(entry)
        if not differing:
            return "within_tolerance"
        earliest = min(item.times[0] for item in differing)
        found.append(_Difference(number, earliest, len(differing)))
        return None

    def _list(
        self,
        table: _Table,
        groups: list[_Group],
        limits: Limits,
        options: Options,
        outcome: ParseOutcome,
        counts: Counter[str],
    ) -> str:
        """List files up to the limit. Return how to get the rest, or nothing if all fit."""
        first, last = options.range_ticks
        if not options.has_range:
            groups = sorted(groups, key=lambda group: (len(group.files), group.first))
        advice = ""
        started = None
        for group in groups:
            for item in group.files:
                if (first is not None and item.created < first) or (
                    last is not None and item.created > last
                ):
                    counts["outside_time_range"] += 1
                    continue
                started = item.created if started is None else started
                if advice or len(outcome.records) + item.names > limits.max_records:
                    advice = advice or self._advice(options, started, item.created)
                    counts["over_limit"] += 1
                    continue
                entry = _decode(item.number, table.read(item.number))
                if entry is None or entry.standard is None:
                    raise ValueError("a record changed while it was read")
                table.merge_extensions(entry)
                for name in _names_that_differ(entry):
                    outcome.records.append(
                        self._record(
                            table, entry, entry.standard, name, len(outcome.records), group, options
                        )
                    )
                counts["reported"] += 1
                group.listed += 1
        return advice

    @staticmethod
    def _advice(options: Options, started: int, stopped: int) -> str:
        if not options.has_range:
            return (
                "Files from the smallest bursts are listed first. The burst entries show which "
                "bursts are incomplete. Set a time range to list one of them."
            )
        moment = filetime_to_timestamp(stopped).normalized_utc
        if stopped == started or moment is None:
            return "They cannot be reached with a later start time. Raise the limit instead."
        return f"Files are listed in order of time. To continue, set the start to {moment}."

    @staticmethod
    def _record(
        table: _Table,
        entry: _Entry,
        standard: tuple[int, tuple[int, int, int, int]],
        name: _FileName,
        index: int,
        group: _Group,
        options: Options,
    ) -> Record:
        identifier = f"{entry.number}-{entry.sequence}"
        start, times = standard
        ticks = times[0] - name.times[0]
        path, path_note = table.path(name)

        def exact(record: int, offset: int, length: int, derivation: str) -> Provenance:
            # Whether any byte of the value is in the last two bytes of a sector.
            crosses = (offset + 2) // SECTOR != (offset + length + 1) // SECTOR or (
                offset % SECTOR >= SECTOR - 2
            )
            return Provenance(
                availability=Availability.BYTE_EXACT,
                derivation=derivation,
                offset_reference=(
                    OffsetReference.DERIVED_DATA if crosses else OffsetReference.SOURCE_FILE
                ),
                byte_offset=offset if crosses else record * table.record_size + offset,
                byte_length=length,
                record_identifier=identifier,
                limitation=(
                    "The value includes the last two bytes of a sector, where NTFS stores a check "
                    f"value. The offset is inside MFT record {record} after those bytes were "
                    "restored, and the raw bytes are the restored ones."
                    if crosses
                    else None
                ),
            )

        def calculated(derivation: str, limitation: str) -> Provenance:
            return Provenance(
                availability=Availability.RECORD_LEVEL,
                derivation=derivation,
                record_identifier=identifier,
                limitation=limitation,
            )

        def time_field(prefix: str, label: str, record: int, data: bytes, offset: int, value: int):
            return Field(
                name=f"{prefix}_{label}",
                value_type="timestamp",
                raw_hex=data[offset : offset + 8].hex(),
                parsed_value=None,
                timestamp=filetime_to_timestamp(value),
                provenance=exact(record, offset, 8, "Fixed position in the attribute."),
            )

        fields = [
            Field(
                name="file_name",
                value_type="string",
                raw_hex=name.raw_name.hex(),
                parsed_value=name.name,
                provenance=exact(
                    name.record,
                    name.offset + 66,
                    len(name.raw_name),
                    "$FILE_NAME, length from the attribute.",
                ),
                warnings=(
                    ("The name is not valid UTF-16LE. Only the raw bytes are given.",)
                    if name.name is None
                    else ()
                ),
            ),
            Field(
                name="path",
                value_type="string",
                raw_hex=None,
                parsed_value=path,
                provenance=calculated(
                    "Built from the $FILE_NAME of each parent record.",
                    "Put together from several records, as they are now.",
                ),
                warnings=(path_note,) if path_note else (),
            ),
            Field(
                name="created_difference_ticks",
                value_type="integer",
                raw_hex=None,
                # A signed 64-bit field cannot hold every possible difference.
                parsed_value=ticks if abs(ticks) < 2**63 else None,
                provenance=calculated(
                    "$STANDARD_INFORMATION created minus $FILE_NAME created, in 100 ns ticks.",
                    "Calculated from two values that are both listed here.",
                ),
            ),
            Field(
                name="created_difference",
                value_type="string",
                raw_hex=None,
                parsed_value=_difference_text(ticks),
                provenance=calculated(
                    "The same difference in words.",
                    "Calculated from two values that are both listed here.",
                ),
            ),
        ]
        burst_rule = (
            f"Differing files whose $FILE_NAME created times are at most "
            f"{options.burst_gap_seconds} s apart from one to the next."
        )
        fields += [
            Field(
                name="burst_files",
                value_type="integer",
                raw_hex=None,
                parsed_value=len(group.files),
                provenance=calculated(burst_rule, "Calculated from many records."),
            ),
            Field(
                name="burst_start",
                value_type="string",
                raw_hex=None,
                parsed_value=filetime_to_timestamp(group.first).normalized_utc,
                provenance=calculated(burst_rule, "Calculated from many records."),
            ),
        ]
        for position, label in enumerate(_TIMES):
            fields.append(
                time_field(
                    "si", label, entry.number, entry.data, start + 8 * position, times[position]
                )
            )
        for position, label in enumerate(_TIMES):
            fields.append(
                time_field(
                    "fn",
                    label,
                    name.record,
                    name.data,
                    name.offset + 8 + 8 * position,
                    name.times[position],
                )
            )
        fields.append(
            Field(
                name="parent_record",
                value_type="integer",
                raw_hex=name.data[name.offset : name.offset + 6].hex(),
                parsed_value=name.parent,
                provenance=exact(name.record, name.offset, 6, "First 6 bytes of $FILE_NAME."),
            )
        )
        fields.append(
            Field(
                name="name_space",
                value_type="string",
                raw_hex=name.data[name.offset + 65 : name.offset + 66].hex(),
                parsed_value=_NAMESPACES.get(name.namespace, f"Unknown ({name.namespace})"),
                provenance=exact(name.record, name.offset + 65, 1, "Fixed position in $FILE_NAME."),
            )
        )

        warnings = []
        if entry.flags & 2:
            warnings.append("This is a folder.")
        if not entry.in_use:
            warnings.append("The file is deleted. The record can be reused at any time.")
        if entry.stored_number is not None and entry.stored_number != entry.number:
            warnings.append(
                f"The record says it is number {entry.stored_number}, but it is at the position "
                f"of number {entry.number}."
            )
        if entry.problems:
            warnings.append("The record is partly damaged. See the processing issues.")
        if len(_preferred(entry.names)) > 1:
            warnings.append("The file has several names (hard links). Each is compared by itself.")
        return Record(
            record_index=index,
            record_identifier=identifier,
            recovery_status=(
                RecoveryStatus.DAMAGED
                if entry.problems
                else RecoveryStatus.ACTIVE
                if entry.in_use
                else RecoveryStatus.RECOVERED
            ),
            provenance=Provenance(
                availability=Availability.BYTE_EXACT,
                derivation="Record number times record size.",
                offset_reference=OffsetReference.SOURCE_FILE,
                byte_offset=entry.number * table.record_size,
                byte_length=table.record_size,
                record_identifier=identifier,
            ),
            fields=tuple(fields),
            warnings=tuple(warnings),
        )


# Every record is counted in exactly one of these.
_RESULTS = (
    "reported",
    "within_tolerance",
    "over_limit",
    "outside_time_range",
    "created_time_not_set",
    "no_file_name",
    "no_standard_information",
    "extension_record",
    "never_used",
    "damaged",
)
