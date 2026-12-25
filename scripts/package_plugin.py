"""Assemble the installable Autopsy plugin and a reproducible ZIP.

The plugin folder in the repository is not installable by itself: it lacks the
native engine, the result schema and the shared validator. This adds them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = "CorroboraArtifactAnalyzer"
SCHEMAS = ROOT / "src" / "corrobora_engine" / "schemas"
DOCUMENTS = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "licenses/PYTHON_INCLUDED_SOFTWARE.txt",
    "docs/INSTALLATION.md",
    "docs/COMPATIBILITY.md",
    "docs/LIMITATIONS.md",
)
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def current_platform() -> tuple[str, str]:
    """Return the folder name used by the plugin and the name used for the ZIP."""
    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("Only x64 builds are supported.")
    if sys.platform == "win32":
        return "windows-x64", "Windows-x64"
    if sys.platform.startswith("linux"):
        return "linux-x64", "Linux-x64"
    raise SystemExit("Only Windows and Linux builds are supported.")


def python_license() -> Path:
    """The licence of the bundled Python runtime. It must ship with the engine."""
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    candidates = (
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(os.__file__).parent / "LICENSE.txt",
        Path("/usr/share/doc") / version / "copyright",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit("The licence of the Python runtime was not found.")


def assemble(engine_dir: Path, stage: Path, folder: str) -> Path:
    target = stage / PLUGIN
    if target.exists():
        shutil.rmtree(target)
    source = ROOT / "plugins" / PLUGIN
    (target / "config").mkdir(parents=True)
    for path in sorted(source.glob("*.py")):
        shutil.copyfile(path, target / path.name)
    shutil.copyfile(source / "README.md", target / "README.md")
    shutil.copyfile(source / "config" / "plugin.json", target / "config" / "plugin.json")
    shutil.copyfile(SCHEMAS / "result.schema.json", target / "config" / "result.schema.json")
    name = "corrobora_schema_validator.py"
    shutil.copyfile(SCHEMAS / name, target / name)
    for document in DOCUMENTS:
        shutil.copyfile(ROOT / document, target / Path(document).name)
    shutil.copyfile(python_license(), target / "PYTHON_LICENSE.txt")

    # Links are followed, so the package contains only regular files.
    engine = target / "bin" / folder
    shutil.copytree(engine_dir, engine)
    executable = "corrobora-engine.exe" if folder.startswith("windows") else "corrobora-engine"
    if not (engine / executable).is_file():
        raise SystemExit(f"{executable} was not found in {engine_dir}")
    files = {
        path.relative_to(engine).as_posix(): sha256(path)
        for path in sorted(engine.rglob("*"))
        if path.is_file()
    }
    manifest = {"executable": executable, "files": files}
    (engine / "engine-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n"
    )
    return target


def write_zip(target: Path, destination: Path) -> None:
    executables = {"corrobora-engine", "corrobora-engine.exe"}
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(target.rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(target.parent).as_posix(), _ZIP_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                mode = 0o755 if path.name in executables else 0o644
                info.external_attr = (0o100000 | mode) << 16
                archive.writestr(info, path.read_bytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--engine-dir", type=Path, default=ROOT / "dist" / "engine" / "corrobora-engine"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    folder, label = current_platform()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]

    args.output.mkdir(parents=True, exist_ok=True)
    target = assemble(args.engine_dir, args.output / "plugin", folder)
    archive = args.output / f"Corrobora-Autopsy-v{version}-{label}.zip"
    write_zip(target, archive)
    checksums = [f"{sha256(path)}  {path.name}" for path in sorted(args.output.glob("*.zip"))]
    (args.output / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", "utf-8", newline="\n")
    print(archive)
    return 0


if __name__ == "__main__":
    sys.exit(main())
