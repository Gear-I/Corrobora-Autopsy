"""Compare the $MFT parser with MFTECmd by Eric Zimmerman, name by name.

    MFTECmd.exe -f <$MFT> --csv <folder> --csvf mft.csv --at
    python scripts/compare_mft_with_mftecmd.py --mft <$MFT> --csv <folder>/mft.csv

Needs --at: without it MFTECmd leaves out $FILE_NAME times that equal the others.
Prints counts and record numbers only, never a name or path, so that the output
of a run on real data can be shared. Uses the parser's internals on purpose: the
engine's output contains only the files that differ.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from corrobora_engine.parsers import mft
from corrobora_engine.provenance import SourceFile
from corrobora_engine.utilities.limits import Limits
from corrobora_engine.utilities.options import Options
from corrobora_engine.utilities.timestamps import datetime_to_filetime

COLUMNS = ("Created", "LastModified", "LastRecordChange", "LastAccess")
EXAMPLES = 5


def ticks(text: str) -> int:
    """Read MFTECmd's time independently of how the engine writes times."""
    if not text:
        return 0
    moment = datetime.fromisoformat(text[:19]).replace(tzinfo=UTC)
    return datetime_to_filetime(moment, int(text[20:].ljust(7, "0") or 0))


def read_csv(path: Path) -> dict[int, list[dict]]:
    rows = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["IsAds"] == "True":  # a data stream, not a name of the file
                continue
            rows[int(row["EntryNumber"])].append(
                {
                    "sequence": int(row["SequenceNumber"]),
                    "in use": row["InUse"] == "True",
                    "folder": row["IsDirectory"] == "True",
                    "parent": (int(row["ParentEntryNumber"]), int(row["ParentSequenceNumber"])),
                    "name": row["FileName"],
                    "SI times": tuple(ticks(row[f"{name}0x10"]) for name in COLUMNS),
                    "FN times": tuple(ticks(row[f"{name}0x30"]) for name in COLUMNS),
                    "path": row["ParentPath"],
                }
            )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mft", type=Path, required=True)
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args()

    csv.field_size_limit(2**31 - 1)
    theirs = read_csv(args.csv)
    left = {number: list(rows) for number, rows in theirs.items()}  # not matched yet
    counts: Counter[str] = Counter()
    mismatches: Counter[str] = Counter()
    examples = defaultdict(list)

    def differs(what: str, number: int) -> None:
        mismatches[what] += 1
        if len(examples[what]) < EXAMPLES:
            examples[what].append(number)

    found: list[mft._Difference] = []
    original = mft._group

    def group(items: list[mft._Difference], gap: int) -> list[mft._Group]:
        found.extend(items)
        return original(items, gap)

    with SourceFile(args.mft, Limits().max_input_bytes) as source:
        table = mft._Table(source, mft.MftParser._record_size(source) or 0)
        table.index_extensions()
        for number, raw in table.raw_records():
            try:
                entry = mft._decode(number, raw)
            except mft._Damaged:
                counts["damaged records"] += 1
                for _ in left.pop(number, []):
                    differs("name in a record that is damaged for the parser", number)
                continue
            if entry is None or entry.base:
                counts["never used or extension records"] += 1
                continue
            table.merge_extensions(entry)
            ours = mft._preferred(entry.names)
            # MFTECmd files a record under the number stored in it, the parser under its position.
            filed = number
            if entry.stored_number not in (None, number) and ours:
                counts["records at another position than their number"] += 1
                filed = entry.stored_number
            rows = left.get(filed, [])
            counts["records"] += 1
            counts["records in use" if entry.in_use else "deleted records"] += 1
            standard = entry.standard[1] if entry.standard else (0, 0, 0, 0)
            for name in ours:
                counts["names"] += 1
                parent = (name.parent, name.parent_sequence)
                same = [r for r in rows if r["name"] == name.name and r["parent"] == parent]
                same = [r for r in same if r["sequence"] == entry.sequence] or same
                match = next((r for r in same if r["FN times"] == name.times), None)
                match = match or next(iter(same), None)
                if match is None:
                    differs("name or parent not found", number)
                    continue
                rows.remove(match)
                match["position"] = number
                counts["names compared"] += 1
                counts["times compared"] += 8
                for what, value in {
                    "sequence": entry.sequence,
                    "in use": entry.in_use,
                    "folder": bool(entry.flags & 2),
                    "SI times": standard,
                    "FN times": name.times,
                }.items():
                    if match[what] != value:
                        differs(what, number)
                path, note = table.path(name)
                if note:
                    counts["paths we call unknown"] += 1
                elif "." + path.rpartition("/")[0].replace("/", "\\") != match["path"]:
                    state = "in use" if entry.in_use else "deleted"
                    differs(f"path, file {state}", number)
                else:
                    counts["paths equal"] += 1
            for row in rows:  # names of this record that only MFTECmd found
                if (row["sequence"], row["SI times"]) == (entry.sequence, standard):
                    row.setdefault("position", number)

        for number, rows in left.items():
            for _ in rows:
                differs("name only in MFTECmd", number)

        mft._group = group
        mft.MftParser().parse(source, Limits(max_records=1), Options())

    # By the parser's position. A row that fits no record has only its number; it is reported above.
    expected = {
        row.get("position", number)
        for number, rows in theirs.items()
        for row in rows
        if row["SI times"][0]
        and row["FN times"][0]
        and abs(row["SI times"][0] - row["FN times"][0]) > mft.TOLERANCE_TICKS
    }
    ours_differ = {item.number for item in found}
    counts["files that differ, by the parser"] = len(ours_differ)
    counts["files that differ, by MFTECmd's times"] = len(expected)
    for number in sorted(ours_differ ^ expected):
        differs("differs in one tool only", number)

    for name, count in counts.items():
        print(f"{count:10,d}  {name}")
    for name, count in mismatches.items():
        print(f"MISMATCH {count:,d}  {name}, for example records {examples[name]}")
    print("Differences found." if mismatches else "No differences from MFTECmd.")
    return 1 if mismatches or not counts["names compared"] else 0


if __name__ == "__main__":
    sys.exit(main())
