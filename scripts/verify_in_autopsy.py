"""End-to-end check: run the packaged plugin inside an installed Autopsy.

Uses Autopsy's command-line mode with a separate user folder, so the
examiner's own settings, modules and cases are not used. One exception on
Windows: Autopsy's search server always writes its logs and a port file to
%APPDATA%\\autopsy\\var\\log\\solr. Close Autopsy before running this.

The data source is a logical folder this script fills with synthetic files, or
with --image a disk image that holds the same three files (docs/VALIDATION.md
says how to make one). The data source is hashed before and after. Ingest runs
twice, to check for duplicates. The case database is opened read-only, after
Autopsy has exited. The first start of a new profile can take several minutes.

An Autopsy window opens several times. It needs no clicks; closing it stops the
check.

Autopsy can leave its search server running. This script stops the one that
belongs to its own --work folder, and no other.

This covers command-line ingest only. docs/VALIDATION.md lists what still has
to be checked by hand in the Autopsy window.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

import demo_builder  # noqa: E402

MODULE = "Corrobora Artifact Analyzer"
CASE = "verify"
SEARCH_PORT = 23232
# Autopsy enables any module that is not listed as disabled.
OTHER_MODULES = (
    "Android Analyzer",
    "Android Analyzer (aLEAPP)",
    "Central Repository",
    "Cyber Triage Malware Scanner",
    "DJI Drone Analyzer",
    "Data Source Integrity",
    "Email Parser",
    "Embedded File Extractor",
    "Encryption Detection",
    "Extension Mismatch Detector",
    "File Type Identification",
    "GPX Parser",
    "Hash Lookup",
    "Interesting Files Identifier",
    "Keyword Search",
    "PhotoRec Carver",
    "Picture Analyzer",
    "Plaso",
    "Recent Activity",
    "Virtual Machine Extractor",
    "YARA Analyzer",
    "iOS Analyzer (iLEAPP)",
)
QUERY = """
SELECT a.artifact_id, t.type_name, f.name, at.type_name, b.value_type, b.value_text, b.value_int64
FROM blackboard_artifacts a
JOIN blackboard_artifact_types t ON t.artifact_type_id = a.artifact_type_id
JOIN blackboard_attributes b ON b.artifact_id = a.artifact_id
JOIN blackboard_attribute_types at ON at.attribute_type_id = b.attribute_type_id
JOIN tsk_files f ON f.obj_id = a.obj_id
WHERE t.type_name LIKE 'CORROBORA_%'
ORDER BY a.artifact_id
"""


def run_autopsy(args: argparse.Namespace, user: Path, *arguments: str) -> None:
    command = [
        str(args.autopsy),
        "--userdir",
        str(user),
        "--cachedir",
        str(user.parent / "cache"),
        "--nosplash",
        *arguments,
    ]
    with (user.parent / "autopsy.log").open("ab") as stream:
        process = subprocess.Popen(
            command, stdout=stream, stderr=stream, stdin=subprocess.DEVNULL, start_new_session=True
        )
        try:
            code = process.wait(args.timeout)
        except subprocess.TimeoutExpired:
            stop_tree(process)
            raise SystemExit(f"Autopsy did not finish in {args.timeout} seconds.") from None
    if code != 0:
        raise SystemExit(f"Autopsy ended with exit code {code}.")


def hash_files(folder: Path) -> dict[str, str]:
    hashes = {}
    for path in sorted([folder] if folder.is_file() else folder.iterdir()):
        with path.open("rb") as stream:
            hashes[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def stop_tree(process: subprocess.Popen) -> None:
    """Stop only what this script started, including Autopsy's search server."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], check=False)
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(30)


def stop_search_server(user: Path) -> None:
    """Stop a search server left behind by this run, found by its data folder."""
    if sys.platform == "win32":
        script = (
            "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | "
            "Where-Object { $_.CommandLine -and $_.CommandLine.Contains($env:CORROBORA_SOLR) } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
        )
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
    else:
        command = ["pkill", "-f", "--", re.escape(f"-Dsolr.solr.home={user / 'solr'}")]
    subprocess.run(
        command,
        env={**os.environ, "CORROBORA_SOLR": f'-Dsolr.solr.home="{user / "solr"}"'},
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )


def search_port_in_use() -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", SEARCH_PORT)) == 0


def query(case: Path, sql: str) -> list[tuple]:
    connection = sqlite3.connect((case / "autopsy.db").as_uri() + "?mode=ro", uri=True)
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


def read_artifacts(case: Path) -> dict[int, dict]:
    artifacts: dict[int, dict] = {}
    for artifact, kind, name, attribute, value_type, text, number in query(case, QUERY):
        entry = artifacts.setdefault(artifact, {"type": kind, "file": name, "values": {}})
        entry["values"][attribute] = number if value_type == 2 else text
    return artifacts


def check(first: dict, second: dict, samples: dict[str, bytes], case: Path) -> list[str]:
    problems = []
    for kind, expected in (("CORROBORA_SYNTHETIC_DEMO", 6), ("CORROBORA_PROCESSING_ISSUE", 4)):
        expected = expected if samples else 0
        count = sum(item["type"] == kind for item in first.values())
        if count != expected:
            problems.append(f"expected {expected} {kind}, found {count}")
    if first != second:
        problems.append("the second ingest changed or duplicated the artifacts")
    for item in first.values():
        if item["type"] != "CORROBORA_SYNTHETIC_DEMO":
            continue
        data = samples[item["file"]]
        for field in json.loads(item["values"]["CORROBORA_FIELD_DETAILS"]):
            place = field["provenance"]
            raw = data[place["byte_offset"] : place["byte_offset"] + place["byte_length"]]
            if raw.hex() != field["raw_hex"]:
                problems.append(f"{item['file']}: a value does not match the evidence bytes")
    if any("corrobora-" in path.name for path in case.rglob("*")):
        problems.append("temporary working folders were left behind")
    return problems


def check_mft(artifacts: dict, log: list[dict]) -> list[str]:
    """Compare the $MFT artifacts with what was done to the image."""
    wanted = {
        item["record"]: item["ticks"]
        for item in log
        if item["action"] == "change created time" and abs(item["ticks"]) > 20_000_000
    }
    found = {}
    problems = []
    for item in artifacts.values():
        if item["type"] != "CORROBORA_MFT_CREATED_DIFFERENCE":
            continue
        values = item["values"]
        details = {field["name"]: field for field in json.loads(values["CORROBORA_FIELD_DETAILS"])}
        ticks = details["created_difference_ticks"]["parsed_value"]
        found[int(values["CORROBORA_RECORD_ID"].split("-")[0])] = ticks
        if abs(values["CORROBORA_MFT_DIFFERENCE_SECONDS"]) != abs(ticks) // 10_000_000:
            problems.append("the difference in seconds is wrong")
    if found != wanted:
        problems.append(f"$MFT differences {found} do not match the action log {wanted}")
    summaries = [i["values"] for i in artifacts.values() if i["type"] == "CORROBORA_MFT_SUMMARY"]
    if [item["CORROBORA_MFT_FILES_REPORTED"] for item in summaries] != [len(wanted)]:
        problems.append("the $MFT summary is missing or wrong")
    bursts = [i["values"] for i in artifacts.values() if i["type"] == "CORROBORA_MFT_BURST"]
    for name in ("CORROBORA_MFT_BURST_FILES", "CORROBORA_MFT_BURST_LISTED"):
        if sum(item[name] for item in bursts) != len(wanted):
            problems.append(f"the bursts do not account for every file: {name}")
    return problems


def windows_disk_log(image: Path) -> list[dict]:
    """Every difference on a disk of make_windows_ntfs_test.ps1, in the form check_mft reads.

    Worked out with the parser's own reading of the $MFT, so this checks the way
    through Autopsy, not the parser. check_windows_ntfs_test.py and the comparison
    with MFTECmd check the parser.
    """
    import check_windows_ntfs_test as checker

    log = json.loads((image.parent / "actions.json").read_text("utf-8"))
    data = image.read_bytes()
    if hashlib.sha256(data).hexdigest() != log["image_sha256"]:
        raise SystemExit("The image is not the disk that was logged. Its SHA-256 differs.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mft.bin"
        path.write_bytes(checker.extract_mft(data))
        with checker.SourceFile(path, checker.Limits().max_input_bytes) as source:
            files = checker.read_files(source)
    return [
        {
            "action": "change created time",
            "record": entry.number,
            "ticks": entry.standard[1][0] - name.times[0],
        }
        for found in files.values()
        for entry, name in found
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--autopsy", type=Path, required=True, help="autopsy64.exe or bin/autopsy")
    parser.add_argument(
        "--plugin", type=Path, default=ROOT / "dist" / "plugin" / "CorroboraArtifactAnalyzer"
    )
    parser.add_argument("--work", type=Path, required=True, help="working folder, must not exist")
    parser.add_argument("--image", type=Path, help="disk image with the synthetic files")
    parser.add_argument(
        "--mft-actions", type=Path, help="log of make_ntfs_image.py, if --image was made with it"
    )
    parser.add_argument(
        "--windows-disk",
        action="store_true",
        help="--image is test.vhd of make_windows_ntfs_test.ps1, next to its actions.json",
    )
    parser.add_argument("--timeout", type=int, default=600, help="seconds for each Autopsy run")
    args = parser.parse_args()

    if args.windows_disk and not args.image:
        raise SystemExit("--windows-disk needs --image.")
    mft_log = windows_disk_log(args.image) if args.windows_disk else []

    work = args.work.resolve()
    if work.exists():
        raise SystemExit("--work must not exist yet. This script never deletes anything.")
    if search_port_in_use():
        raise SystemExit("Autopsy, or a search server it left behind, is running. Close it first.")
    user, cases, evidence = work / "user", work / "cases", work / "evidence"
    settings = user / "config" / "ModuleConfig" / "IngestSettings"
    for folder in (user / "python_modules", settings, cases, evidence):
        folder.mkdir(parents=True)
    shutil.copytree(args.plugin, user / "python_modules" / args.plugin.name)
    samples = {} if args.windows_disk else demo_builder.files()
    for name, data in samples.items():
        (evidence / name).write_bytes(data)
    (settings / "CommandLineModeContext.properties").write_text(
        f"Enabled_Ingest_Modules={MODULE}\nDisabled_Ingest_Modules={', '.join(OTHER_MODULES)}\n",
        "utf-8",
    )

    # Without this, a new profile waits for a click on a Central Repository notice.
    repository = user / "config" / "ModuleConfig" / "CentralRepository"
    repository.mkdir()
    (repository / "CentralRepository.properties").write_text(
        "initialized=true\ndb.useCentralRepo=false\n", "utf-8"
    )

    source = args.image.resolve(strict=True) if args.image else evidence
    hashes = hash_files(source)
    location = (f"--caseName={CASE}", f"--caseBaseDir={cases}")
    try:
        run_autopsy(
            args,
            user,
            *location,
            "--createCase",
            "--addDataSource",
            f"--dataSourcePath={source}",
            "--runIngest",
        )
        found = sorted(cases.glob("*/autopsy.db"))
        if len(found) != 1:
            raise SystemExit(f"Autopsy created no case. See {work / 'autopsy.log'}")
        case = found[0].parent
        names = {name for (name,) in query(case, "SELECT name FROM tsk_files")}
        if not names.issuperset(samples):
            raise SystemExit(
                "Autopsy did not add the data source, so the plugin was not tested. "
                f"See {case / 'Log'}"
            )
        first = read_artifacts(case)

        ((source_id,),) = query(case, "SELECT obj_id FROM data_source_info")
        run_autopsy(args, user, *location, "--runIngest", f"--dataSourceObjectId={source_id}")
        second = read_artifacts(case)
    finally:
        stop_search_server(user)

    problems = check(first, second, samples, case)
    if args.windows_disk:
        problems += check_mft(first, mft_log)
    if args.mft_actions:
        problems += check_mft(first, json.loads(args.mft_actions.read_text("utf-8")))
    if hash_files(source) != hashes:
        problems.append("the data source changed during the run")
    summary = {
        "data_source_sha256": hashes,
        "case": str(case),
        "artifacts_after_first_ingest": len(first),
        "artifacts_after_second_ingest": len(second),
        "problems": problems,
    }
    print(json.dumps(summary, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
