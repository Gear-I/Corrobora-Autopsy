"""Make a small NTFS image with known file activity, and a log of every action.

Linux only, with ntfs-3g:

    truncate -s 64M mft-test.img && mkntfs -F -Q -q mft-test.img && mkdir mnt
    ntfs-3g "$PWD/mft-test.img" "$PWD/mnt"
    python3 scripts/make_ntfs_image.py activity mnt actions.json
    fusermount3 -u mnt
    python3 scripts/make_ntfs_image.py times mft-test.img actions.json

The second step changes created times in $STANDARD_INFORMATION directly in the
image. ntfs-3g cannot do that: it copies the new time to $FILE_NAME as well.

ntfs-3g writes the image, not Windows. That tests how the parser reads NTFS
structures, not how Windows behaves.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests" / "fixtures"))

import demo_builder

DAY = 86_400 * 10_000_000


def change_times(image: Path, log: list[dict]) -> None:
    """Carry out the planned changes. Finds each record by its own record number."""
    planned = {item["record"]: item for item in log if item["action"] == "change created time"}
    data = bytearray(image.read_bytes())
    for offset in range(0, len(data), 1024):
        if data[offset : offset + 4] != b"FILE":
            continue
        item = planned.pop(struct.unpack_from("<I", data, offset + 44)[0], None)
        if item is None:
            continue
        attribute = offset + struct.unpack_from("<H", data, offset + 20)[0]
        if struct.unpack_from("<I", data, attribute)[0] != 0x10:
            raise SystemExit("The first attribute is not $STANDARD_INFORMATION.")
        place = attribute + 24
        (before,) = struct.unpack_from("<Q", data, place)
        struct.pack_into("<Q", data, place, before + item["ticks"])
        item.update(before=before, after=before + item["ticks"])
        item["time_utc"] = datetime.now(UTC).isoformat()
    if planned:
        raise SystemExit(f"Records not found: {sorted(planned)}")
    image.write_bytes(data)


def main() -> int:
    step, root, log_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    if step == "times":
        log = json.loads(log_path.read_text("utf-8"))
        change_times(root, log)
    else:
        log = do_activity(root)
    log_path.write_text(json.dumps(log, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return 0


def do_activity(root: Path) -> list[dict]:
    log: list[dict] = []

    def note(action: str, path: Path, **details: str | int) -> None:
        moment = datetime.now(UTC).isoformat()
        name = "/" + path.relative_to(root).as_posix()
        log.append({"time_utc": moment, "action": action, "path": name, **details})

    def create(name: str) -> Path:
        path = root / name
        for folder in reversed(path.relative_to(root).parents[:-1]):
            if not (root / folder).exists():
                (root / folder).mkdir()
                note("create folder", root / folder)
        path.write_bytes(b"synthetic\n")
        note("create", path)
        return path

    def shift_created(path: Path, ticks: int) -> None:
        """Plan a change for the second step."""
        note("change created time", path, ticks=ticks, record=path.stat().st_ino)

    for number in range(20):
        create(f"plain/file {number:02d}.txt")
    shift_created(create("changed/three days earlier.txt"), -3 * DAY)
    shift_created(create("changed/one day later.txt"), DAY)
    shift_created(create("changed/within tolerance.txt"), -10_000_000)
    shift_created(create("changed/just over tolerance.txt"), -20_000_001)
    shift_created(create("changed/ends in one tick.txt"), -DAY - 1)
    shift_created(create("deep/a/b/c/d/e/f.txt"), -DAY)
    shift_created(create("names/日本語 café Ω.txt"), -DAY)

    # The files that scripts/verify_in_autopsy.py looks for.
    for name, data in demo_builder.files().items():
        (root / name).write_bytes(data)
        note("create", root / name)

    path = create("changed/other times only.txt")
    os.utime(path, (1_000_000_000, 1_000_000_000))
    note("change modified and accessed time", path)

    linked = create("links/original.txt")
    # Enough long names to push some of them into extension records.
    for number in range(30):
        name = root / "links" / f"hard link number {number:02d} with a rather long name.txt"
        os.link(linked, name)
        note("hard link", name)
    shift_created(linked, -5 * DAY)

    gone = create("deleted/gone.txt")
    shift_created(gone, -2 * DAY)
    os.sync()
    time.sleep(0.1)
    gone.unlink()
    note("delete", gone)
    return log


if __name__ == "__main__":
    sys.exit(main())
