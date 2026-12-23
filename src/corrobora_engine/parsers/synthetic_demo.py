"""Parser for the Corrobora demonstration format (``.crbdemo``).

NOT AN OPERATIONAL PARSER. The format is invented for this project. No
operating system or application writes it. It exists to exercise the path
from Autopsy to the engine and back, including provenance and damaged input.

Layout, little-endian:

    File header (16 bytes)
        0   8  magic "CRBDEMO1"
        8   2  format version (1)
        10  2  reserved (0)
        12  4  number of records declared

    Record (28 bytes + label)
        0   4  magic "DREC"
        4   4  total record length, including the CRC
        8   4  record id
        12  2  state: 1 = active, 2 = marked deleted
        14  2  label length in bytes
        16  8  FILETIME
        24  n  label, UTF-16LE
        24+n 4 CRC-32 of all preceding record bytes
"""

from __future__ import annotations

import struct
import zlib

from corrobora_engine.models import (
    Availability,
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

_FILE_MAGIC = b"CRBDEMO1"
_FILE_HEADER = struct.Struct("<8sHHI")
_RECORD_MAGIC = b"DREC"
_RECORD_HEADER = struct.Struct("<4sIIHHQ")
_CRC = struct.Struct("<I")
_MIN_RECORD = _RECORD_HEADER.size + _CRC.size
_STATES = {1: RecoveryStatus.ACTIVE, 2: RecoveryStatus.RECOVERED}


def _exact(offset: int, length: int, derivation: str, record_id: str) -> Provenance:
    return Provenance(
        availability=Availability.BYTE_EXACT,
        derivation=derivation,
        offset_reference=OffsetReference.SOURCE_FILE,
        byte_offset=offset,
        byte_length=length,
        record_identifier=record_id,
    )


class SyntheticDemoParser(ArtifactParser):
    name = "synthetic-demo"
    version = "1.0.0"
    artifact_type = "corrobora_synthetic_demo"
    description = (
        "SYNTHETIC demonstration records in an invented format. Not a real forensic artifact."
    )
    file_patterns = ("*.crbdemo",)
    synthetic = True
    limitations = (
        "Synthetic demonstration data in an invented format. It has no evidential meaning.",
        "Offsets are relative to the start of the source file, not to the disk or image.",
        "Parsing stops at the first record whose boundaries cannot be trusted. "
        "The rest of the file is reported as not parsed; no carving is attempted.",
    )

    def matches(self, source: SourceFile) -> bool:
        return source.read_at(0, len(_FILE_MAGIC)) == _FILE_MAGIC

    def parse(self, source: SourceFile, limits: Limits, options: Options) -> ParseOutcome:
        header = source.read_at(0, _FILE_HEADER.size)
        if len(header) < _FILE_HEADER.size or not header.startswith(_FILE_MAGIC):
            raise EngineError(
                "unsupported_format",
                "The input is not a Corrobora demonstration file.",
                ExitCode.INPUT_ERROR,
            )
        _, version, reserved, declared = _FILE_HEADER.unpack(header)
        if version != 1:
            raise EngineError(
                "unsupported_version",
                f"Demonstration format version {version} is not supported.",
                ExitCode.INPUT_ERROR,
            )

        outcome = ParseOutcome(records_declared=declared)
        if reserved != 0:
            outcome.issues.append(
                Issue(
                    Severity.WARNING,
                    "reserved_not_zero",
                    "Reserved header bytes are not zero.",
                    byte_offset=10,
                    byte_length=2,
                )
            )

        offset = _FILE_HEADER.size
        while offset < source.size:
            index = len(outcome.records)
            if index >= limits.max_records:
                self._stop(
                    outcome,
                    source,
                    offset,
                    "record_limit_reached",
                    f"Stopped at the limit of {limits.max_records} records.",
                )
                break
            length = self._read_record(source, offset, index, limits, outcome)
            if length is None:
                break
            offset += length

        if len(outcome.records) != declared:
            outcome.issues.append(
                Issue(
                    Severity.WARNING,
                    "record_count_mismatch",
                    f"The header declares {declared} records; {len(outcome.records)} were read.",
                    byte_offset=12,
                    byte_length=4,
                )
            )
        return outcome

    @staticmethod
    def _stop(
        outcome: ParseOutcome, source: SourceFile, offset: int, code: str, message: str
    ) -> None:
        remaining = source.size - offset
        outcome.bytes_not_parsed = remaining
        outcome.issues.append(
            Issue(
                Severity.ERROR,
                code,
                f"{message} {remaining} bytes from offset {offset} were not parsed.",
                record_index=len(outcome.records),
                byte_offset=offset,
                byte_length=remaining,
            )
        )

    def _read_record(
        self, source: SourceFile, offset: int, index: int, limits: Limits, outcome: ParseOutcome
    ) -> int | None:
        """Append one record and return its length, or stop and return None."""
        remaining = source.size - offset
        header = source.read_at(offset, _RECORD_HEADER.size)
        if remaining < _MIN_RECORD or len(header) < _RECORD_HEADER.size:
            self._stop(outcome, source, offset, "record_truncated", "Truncated record.")
            return None
        magic, length, record_id, state, label_length, filetime = _RECORD_HEADER.unpack(header)
        if magic != _RECORD_MAGIC:
            self._stop(outcome, source, offset, "record_magic_invalid", "Invalid record marker.")
            return None
        if length < _MIN_RECORD or length > remaining or label_length != length - _MIN_RECORD:
            self._stop(outcome, source, offset, "record_length_invalid", "Invalid record length.")
            return None
        if length > limits.max_record_bytes:
            self._stop(
                outcome,
                source,
                offset,
                "record_too_large",
                f"Record of {length} bytes exceeds the {limits.max_record_bytes}-byte limit.",
            )
            return None

        raw = source.read_at(offset, length)
        if len(raw) != length:
            self._stop(outcome, source, offset, "record_truncated", "Truncated record.")
            return None

        warnings: list[str] = []
        status = _STATES.get(state, RecoveryStatus.NOT_DETERMINED)
        if status is RecoveryStatus.NOT_DETERMINED:
            warnings.append(f"Unknown record state {state}.")
            outcome.issues.append(
                Issue(
                    Severity.WARNING,
                    "record_state_unknown",
                    "Unknown record state.",
                    record_index=index,
                    byte_offset=offset + 12,
                    byte_length=2,
                )
            )
        (stored_crc,) = _CRC.unpack_from(raw, length - _CRC.size)
        if zlib.crc32(raw[: -_CRC.size]) != stored_crc:
            status = RecoveryStatus.DAMAGED
            warnings.append("CRC-32 does not match. The values may be wrong.")
            outcome.issues.append(
                Issue(
                    Severity.ERROR,
                    "record_crc_mismatch",
                    "Record CRC-32 does not match.",
                    record_index=index,
                    byte_offset=offset,
                    byte_length=length,
                )
            )

        identifier = str(record_id)
        outcome.records.append(
            Record(
                record_index=index,
                record_identifier=identifier,
                recovery_status=status,
                provenance=_exact(
                    offset, length, "Record boundaries from its length field.", identifier
                ),
                fields=(
                    Field(
                        name="record_id",
                        value_type="integer",
                        raw_hex=raw[8:12].hex(),
                        parsed_value=record_id,
                        provenance=_exact(
                            offset + 8, 4, "Fixed position in the record header.", identifier
                        ),
                    ),
                    self._label_field(raw, offset, label_length, identifier, index, outcome),
                    Field(
                        name="timestamp",
                        value_type="timestamp",
                        raw_hex=raw[16:24].hex(),
                        parsed_value=None,
                        timestamp=filetime_to_timestamp(filetime),
                        provenance=_exact(
                            offset + 16, 8, "Fixed position in the record header.", identifier
                        ),
                    ),
                ),
                warnings=tuple(warnings),
            )
        )
        return length

    @staticmethod
    def _label_field(
        raw: bytes, offset: int, length: int, identifier: str, index: int, outcome: ParseOutcome
    ) -> Field:
        start = _RECORD_HEADER.size
        label = raw[start : start + length]
        warnings: tuple[str, ...] = ()
        text: str | None
        try:
            text = label.decode("utf-16-le")
        except UnicodeDecodeError:
            # Never substitute characters: the raw bytes stay available.
            text = None
            warnings = ("Label is not valid UTF-16LE. Only the raw bytes are given.",)
            outcome.issues.append(
                Issue(
                    Severity.WARNING,
                    "label_not_decodable",
                    "A label is not valid UTF-16LE.",
                    record_index=index,
                    byte_offset=offset + start,
                    byte_length=length,
                )
            )
        return Field(
            name="label",
            value_type="string",
            raw_hex=label.hex(),
            parsed_value=text,
            provenance=_exact(
                offset + start, length, "Position after the header, length from it.", identifier
            ),
            warnings=warnings,
        )
