"""Build the native engine for the current platform with PyInstaller.

One-folder mode is used on purpose: a one-file build unpacks itself into the
user's temporary folder on every run, and leaves it there if it is stopped.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Not needed by the engine. Leaving out OpenSSL and sockets also means the
# packaged engine has no networking code.
EXCLUDED = ("_bz2", "_ctypes", "_hashlib", "_lzma", "_socket", "_ssl", "ssl", "sqlite3", "tkinter")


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
    executable = args.output / "corrobora-engine" / name
    subprocess.run([str(executable), "--version"], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
