"""Compare the $MFT parser with istat from The Sleuth Kit, record by record.

    python scripts/compare_mft_with_istat.py --image mft-test.img --istat istat --icat icat

Every record is compared, not only the reported ones. istat shows the times of
one $FILE_NAME per record, so for a file with several names one of ours has to
match it. Uses the parser's internals on purpose: the engine's output contains
only the files that differ.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from corrobora_engine.parsers import mft
from corrobora_engine.provenance import SourceFile
from corrobora_engine.utilities.limits import Limits
from corrobora_engine.utilities.options import Options
from corrobora_engine.utilities.timestamps import filetime_to_timestamp

# istat prints 1970-01-01 00:00:00, second 0 of Unix time, like a time that is not set.
UNIX_EPOCH = 116_444_736_000_000_000
LABELS = ("Created", "File Modified", "MFT Modified", "Accessed")
TIME = re.compile(r"^(Created|File Modified|MFT Modified|Accessed):\t(.+)$", re.MULTILINE)


def ours(times: tuple[int, ...]) -> tuple[str, ...]:
    """Write our times the way istat does, with nine decimals."""
    result = []
    for value in times:
        text = None if value == UNIX_EPOCH else filetime_to_timestamp(value).normalized_utc
        result.append(f"{text[:10]} {text[11:-1]}00 (UTC)" if text else "not set")
    return tuple(result)


def theirs(text: str, heading: str) -> tuple[str, ...] | None:
    _, found, rest = text.partition(f"{heading} Attribute Values:")
    if not found:
        return None
    times = dict(reversed(TIME.findall(rest.split("\n\n")[0])))
    zero = "0000-00-00 00:00:00 (UTC)"
    return tuple("not set" if times[label] == zero else times[label] for label in LABELS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--istat", default="istat")
    parser.add_argument("--icat", default="icat")
    parser.add_argument("--actions", type=Path, help="log written by make_ntfs_image.py")
    args = parser.parse_args()

    def run(*command: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(command, capture_output=True, check=False)

    counts: Counter[str] = Counter()
    problems = []
    expected = set()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mft.bin"
        path.write_bytes(run(args.icat, str(args.image), "0").stdout)
        with SourceFile(path, Limits().max_input_bytes) as source:
            size = mft.MftParser._record_size(source)
            if size is None:
                raise SystemExit("icat did not return an $MFT.")
            table = mft._Table(source, size)
            table.index_extensions()
            for number, raw in table.raw_records():
                entry = mft._decode(number, raw)
                if entry is None or entry.base:
                    counts["not a base record"] += 1
                    continue
                table.merge_extensions(entry)
                text = run(args.istat, "-z", "UTC", str(args.image), str(number)).stdout.decode()
                standard = theirs(text, "$STANDARD_INFORMATION")
                named = theirs(text, "$FILE_NAME")
                mine = ours(entry.standard[1]) if entry.standard else None
                names = {ours(name.times) for name in entry.names}
                if standard != mine:
                    problems.append(f"record {number}: $STANDARD_INFORMATION {mine} != {standard}")
                if (named is None) != (not names) or (named and named not in names):
                    problems.append(f"record {number}: $FILE_NAME {names} != {named}")
                counts["compared"] += 1
                counts["with both attributes"] += bool(standard and named)
                counts["with several names"] += len(entry.names) > 1
                counts["with extension records"] += bool(table.extension_numbers(entry))
                counts["deleted"] += bool(standard and named and not entry.in_use)
                if entry.standard and any(
                    entry.standard[1][0]
                    and name.times[0]
                    and abs(entry.standard[1][0] - name.times[0]) > mft.TOLERANCE_TICKS
                    for name in entry.names
                ):
                    expected.add(number)
            outcome = mft.MftParser().parse(source, Limits(), Options())

    reported = {int(record.record_identifier.split("-")[0]) for record in outcome.records}
    if reported != expected:
        problems.append(f"reported records {sorted(reported)} != {sorted(expected)}")
    if args.actions:
        changes = {
            item["record"]: item["ticks"]
            for item in json.loads(args.actions.read_text("utf-8"))
            if item["action"] == "change created time"
        }
        found = {
            int(record.record_identifier.split("-")[0]): item.parsed_value
            for record in outcome.records
            for item in record.fields
            if item.name == "created_difference_ticks"
        }
        wanted = {n: ticks for n, ticks in changes.items() if abs(ticks) > mft.TOLERANCE_TICKS}
        if found != wanted:
            problems.append(f"differences {found} do not match the action log {wanted}")
    for record in outcome.records:
        values = {item.name: item.parsed_value for item in record.fields}
        print(record.record_identifier, record.recovery_status.value, values["path"], sep="\t")
        print(f"\t{values['created_difference']}")
    print(dict(counts), dict(outcome.records_by_result or []), outcome.issues, sep="\n")
    print("\n".join(problems) or "No differences from istat.")
    return 1 if problems or not counts["with both attributes"] else 0


if __name__ == "__main__":
    sys.exit(main())
