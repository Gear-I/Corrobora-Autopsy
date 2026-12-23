"""Check the $MFT parser against a disk made by make_windows_ntfs_test.ps1.

    python scripts/check_windows_ntfs_test.py C:\\ntfs-test

Reads test.vhd and actions.json and changes neither. Writes the extracted $MFT
next to them only with --save-mft, for a comparison with MFTECmd.

Checks what has to be true: the times Windows reported are the ones in the $MFT,
and the parser lists exactly the files whose times differ. The table then shows
which actions caused a difference. That is an observation, not a check.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from corrobora_engine.parsers import mft
from corrobora_engine.provenance import SourceFile
from corrobora_engine.utilities.limits import Limits
from corrobora_engine.utilities.options import Options

FRESH = ("create", "create-folder", "create-non-latin")


def volume_start(image: bytes) -> int:
    """Find the NTFS volume: the whole image, or the first NTFS partition in an MBR."""
    if image[3:11] == b"NTFS    ":
        return 0
    if image[510:512] == b"\x55\xaa":
        for entry in range(446, 510, 16):
            start = struct.unpack_from("<I", image, entry + 8)[0] * 512
            if start and image[start + 3 : start + 11] == b"NTFS    ":
                return start
    raise SystemExit("No NTFS volume was found in the image.")


def extract_mft(image: bytes) -> bytes:
    """Read the $MFT through the data runs in its own first record."""
    volume = volume_start(image)
    sector, per_cluster = struct.unpack_from("<HB", image, volume + 11)
    cluster = sector * per_cluster
    (first,) = struct.unpack_from("<Q", image, volume + 48)
    (size,) = struct.unpack_from("<b", image, volume + 64)
    record_size = size * cluster if size > 0 else 1 << -size
    begin = volume + first * cluster
    record = bytearray(image[begin : begin + record_size])
    array, count = struct.unpack_from("<HH", record, 4)
    for index in range(1, count):
        record[index * 512 - 2 : index * 512] = record[array + 2 * index : array + 2 * index + 2]

    (offset,) = struct.unpack_from("<H", record, 20)
    while True:
        kind, length = struct.unpack_from("<II", record, offset)
        if kind == 0xFFFFFFFF or not length:
            raise SystemExit("The $MFT has no data attribute.")
        if kind == 0x20:
            raise SystemExit("The $MFT is too fragmented for this script.")
        if kind == 0x80:
            break
        offset += length
    (total,) = struct.unpack_from("<Q", record, offset + 48)
    place = offset + struct.unpack_from("<H", record, offset + 32)[0]
    data, position = bytearray(), 0
    while record[place]:
        lengths, offsets = record[place] & 15, record[place] >> 4
        place += 1
        clusters = int.from_bytes(record[place : place + lengths], "little")
        place += lengths
        position += int.from_bytes(record[place : place + offsets], "little", signed=True)
        place += offsets
        start = volume + position * cluster
        data += image[start : start + clusters * cluster]
    if len(data) < total:
        raise SystemExit("The $MFT is incomplete.")
    return bytes(data[:total])


def read_files(source: SourceFile) -> dict[str, list[tuple[mft._Entry, mft._FileName]]]:
    """All files by path, not only those the parser would report."""
    table = mft._Table(source, mft.MftParser._record_size(source) or 0)
    table.index_extensions()
    files = defaultdict(list)
    for number, raw in table.raw_records():
        entry = mft._decode(number, raw)
        if entry is None or entry.base or entry.standard is None:
            continue
        table.merge_extensions(entry)
        for name in mft._preferred(entry.names):
            files[table.path(name)[0]].append((entry, name))
    return files


def describe(ticks: int) -> str:
    if ticks == 0:
        return "equal"
    seconds = abs(ticks) / 10_000_000
    size = f"{seconds / 86_400:,.1f} days" if seconds >= 86_400 else f"{seconds:,.7f} s"
    return f"SI {'earlier' if ticks < 0 else 'later'} by {size}"


def check(data: bytes, log: dict) -> tuple[list[str], list[str]]:
    """Return the table lines and the problems."""
    problems = [
        f"{case['id']}: the action failed: {case['error']}"
        for case in log["cases"]
        if case["error"]
    ]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mft.bin"
        path.write_bytes(data)
        with SourceFile(path, Limits().max_input_bytes) as source:
            files = read_files(source)
            outcome = mft.MftParser().parse(source, Limits(), Options())
    reported = {
        item.parsed_value: record
        for record in outcome.records
        for item in record.fields
        if item.name == "path"
    }
    problems += [f"parser issue {issue.code}: {issue.message}" for issue in outcome.issues]

    for item in log["final_times"]:
        live = [found for found in files.get(item["path"], []) if found[0].in_use]
        if len(live) != 1:
            problems.append(f"{item['path']}: found {len(live)} times in the $MFT")
            continue
        times = live[0][0].standard[1]
        if times[:2] != (item["created"], item["modified"]):
            problems.append(f"{item['path']}: the $MFT and Windows give different times")

    lines = [
        "| Action | Created times | `$FILE_NAME` created | Reported |",
        "|---|---|---|---|",
    ]
    expected = set()
    for name, found in files.items():
        for entry, attribute in found:
            if abs(entry.standard[1][0] - attribute.times[0]) > mft.TOLERANCE_TICKS:
                expected.add(name)
    if set(reported) != expected:
        problems.append(f"reported {sorted(set(reported) ^ expected)} differently than expected")

    known = set()
    for case in log["cases"]:
        rows = []
        for name in case["files"]:
            known.add(name)
            found = [x for x in files.get(name, []) if x[0].in_use != case["deleted"]]
            if not found:
                if not case["error"]:
                    problems.append(f"{name}: not found in the $MFT")
                continue
            entry, attribute = found[-1]
            created = attribute.times[0]
            when = "during the action"
            if created < case["start"]:
                when = "before the action"
            elif created > case["end"]:
                when = "after the action"
            if case["id"] in FRESH and when != "during the action":
                problems.append(f"{name}: a new file has a $FILE_NAME time {when}")
            state = "yes" if name in reported else "no"
            row = (describe(entry.standard[1][0] - created), when, state)
            if row not in rows:
                rows.append(row)
        lines += [f"| {case['what']} | {' | '.join(row)} |" for row in rows]

    others = sorted(set(reported) - known)
    lines.append("")
    lines.append(f"Reported files that no action names: {', '.join(others) or 'none'}")
    return lines, problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="OutFolder of make_windows_ntfs_test.ps1")
    parser.add_argument("--save-mft", action="store_true", help="also write mft.bin there")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    log = json.loads((args.folder / "actions.json").read_text("utf-8"))
    if not log["image_sha256"]:
        raise SystemExit("This is a practice run. It has no disk to check.")
    image = (args.folder / "test.vhd").read_bytes()
    if hashlib.sha256(image).hexdigest() != log["image_sha256"]:
        raise SystemExit("test.vhd is not the disk that was logged. Its SHA-256 differs.")
    data = extract_mft(image)
    if args.save_mft:
        (args.folder / "mft.bin").write_bytes(data)
    lines, problems = check(data, log)
    print(f"Windows build {log['windows_build']} ({log['edition']}), {len(log['cases'])} actions")
    for program in log.get("programs", []):
        print(f"Also used: {program['name']} {program['version'] or '(version unknown)'}")
    for item in log.get("skipped", []):
        print(f"Skipped: {item}")
    print(f"$MFT SHA-256 {hashlib.sha256(data).hexdigest()}\n")
    print("\n".join(lines))
    print()
    for problem in problems:
        print(f"PROBLEM {problem}")
    print("Problems found." if problems else "All checks passed.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
