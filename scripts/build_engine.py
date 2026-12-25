"""Build the native engine for the current platform with PyInstaller.

One-folder mode is used on purpose: a one-file build unpacks itself into the
user's temporary folder on every run, and leaves it there if it is stopped.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Not needed by the engine. Leaving out OpenSSL and sockets also means the
# packaged engine has no networking code.
EXCLUDED = (
    "_bz2",
    "_ctypes",
    "_decimal",
    "_hashlib",
    "_lzma",
    "_socket",
    "_ssl",
    "ssl",
    "sqlite3",
    "tkinter",
)
WINDOWS_LIBRARIES = re.compile(
    r"python3\d+\.dll|vcruntime140(_1)?\.dll|(select|unicodedata)\.pyd", re.IGNORECASE
)


def check_windows_libraries(folder: Path) -> None:
    """Remove copies of the Universal C Runtime, and stop at any library that is not expected.

    PyInstaller takes the runtime from whichever program on the search path has it. Windows 10 and
    later never use such a copy: they always load their own.
    """
    for path in sorted(folder.rglob("*")):
        name = path.name.lower()
        if name == "ucrtbase.dll" or name.startswith("api-ms-win-"):
            path.unlink()
        elif path.suffix.lower() in (".dll", ".pyd") and not WINDOWS_LIBRARIES.fullmatch(name):
            raise SystemExit(f"Unexpected library in the engine: {path.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "engine")
    parser.add_argument("--work", type=Path, default=ROOT / "build" / "pyinstaller")
    args = parser.parse_args()
    schemas = ROOT / "src" / "corrobora_engine" / "schemas"
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--console",
        "--noupx",
        "--log-level",
        "WARN",
        "--name",
        "corrobora-engine",
        "--paths",
        str(ROOT / "src"),
        "--add-data",
        f"{schemas / 'request.schema.json'}:corrobora_engine/schemas",
        "--add-data",
        f"{schemas / 'result.schema.json'}:corrobora_engine/schemas",
        "--distpath",
        str(args.output),
        "--workpath",
        str(args.work),
        "--specpath",
        str(args.work),
    ]
    for name in EXCLUDED:
        command += ["--exclude-module", name]
    command.append(str(ROOT / "src" / "corrobora_engine" / "__main__.py"))
    subprocess.run(command, check=True)

    name = "corrobora-engine.exe" if sys.platform == "win32" else "corrobora-engine"
    if sys.platform == "win32":
        check_windows_libraries(args.output / "corrobora-engine")
    executable = args.output / "corrobora-engine" / name
    subprocess.run([str(executable), "--version"], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
