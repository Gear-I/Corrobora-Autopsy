"""Pack the files a tester needs for docs/WINDOW_TEST.md, all with invented content.

The Windows disk is not included. A tester makes it with the enclosed script.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

import demo_builder  # noqa: E402

CANCEL_FILES = 120
COPIED = ("docs/WINDOW_TEST.md", "scripts/make_windows_ntfs_test.ps1", "LICENSE")


def contents() -> dict[str, bytes]:
    kit = {f"1-demo/{name}": data for name, data in demo_builder.files().items()}
    for number in range(1, CANCEL_FILES + 1):
        kit[f"2-cancel/copy-{number:03}.crbdemo"] = demo_builder.sample()
    for name in COPIED:
        kit[Path(name).name] = (ROOT / name).read_bytes()
    return kit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    args.output.mkdir(parents=True, exist_ok=True)
    folder = f"Corrobora-Test-Files-v{version}"
    archive = args.output / f"{folder}.zip"
    with ZipFile(archive, "w") as stream:
        for name, data in sorted(contents().items()):
            info = ZipInfo(f"{folder}/{name}", (1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            stream.writestr(info, data)
    print(archive)
    return 0


if __name__ == "__main__":
    sys.exit(main())
