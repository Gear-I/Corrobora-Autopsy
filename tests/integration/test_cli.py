import hashlib
import json

import demo_builder as builder
import mft_builder as mft
import pytest
from conftest import FIXTURES


def test_version_help_and_listing(run_engine):
    assert run_engine("--version").stdout.strip() == b"corrobora-engine 0.3.0"
    assert run_engine("--help").code == 0
    listing = run_engine("list-parsers")
    assert listing.code == 0
    assert [parser["name"] for parser in listing.document["parsers"]] == [
        "ntfs-mft",
        "synthetic-demo",
    ]
    assert [parser["synthetic"] for parser in listing.document["parsers"]] == [False, True]


def test_inspect(run_engine):
    path = FIXTURES / "sample.crbdemo"
    document = run_engine("inspect", path).document
    assert document["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert document["matching_parsers"] == ["synthetic-demo"]


def test_mft_from_the_command_line(run_engine, tmp_path):
    root = mft.reference(5, 5)
    early = (mft.T0 - mft.DAY, *mft.SAME[1:])
    path = tmp_path / "$MFT"
    path.write_bytes(mft.table({6: mft.record(6, mft.standard(early), mft.file_name("a", root))}))
    assert run_engine("inspect", path).document["matching_parsers"] == ["ntfs-mft"]
    result = run_engine("analyze", "--parser", "ntfs-mft", "--input", path)
    assert result.code == 0
    assert result.document["status"] == "complete"
    assert result.document["statistics"]["records_examined"] == 7
    assert result.document["statistics"]["records_returned"] == 1
    assert result.document["bursts"]["entries"][0]["files"] == 1

    later = ("--created-from", "2100-01-01T00:00:00Z")
    outside = run_engine("analyze", "--parser", "ntfs-mft", "--input", path, *later)
    assert outside.document["records"] == []
    assert outside.document["options"]["created_from"] == later[1]
    wrong = run_engine("analyze", "--parser", "ntfs-mft", "--input", path, "--created-to", "x")
    assert wrong.code == 2
    assert wrong.document["issues"][0]["code"] == "invalid_option"


def test_output_is_deterministic_ascii_and_the_only_thing_on_stdout(analyze):
    first = analyze(builder.sample())
    assert first.stdout == analyze(builder.sample()).stdout
    first.stdout.decode("ascii")
    assert first.stdout.count(b"\n") == 1
    assert b"\r" not in first.stdout


def test_input_is_not_modified(run_engine, tmp_path):
    path = tmp_path / "a.crbdemo"
    path.write_bytes(builder.damaged_sample())
    path.chmod(0o444)
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    run_engine("analyze", "--parser", "synthetic-demo", "--input", path)
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert [item.name for item in tmp_path.iterdir()] == ["a.crbdemo"]
    path.chmod(0o644)


def test_diagnostics_do_not_leak_evidence(analyze):
    result = analyze(builder.damaged_sample())
    assert "alpha" not in result.stderr
    assert "crbdemo" not in result.stderr
    for line in result.stderr.splitlines():
        json.loads(line)


@pytest.mark.parametrize(
    ("change", "code", "issue"),
    [
        ({"max_records": 2}, 3, "record_limit_reached"),
        ({"max_record_bytes": 30}, 3, "record_too_large"),
        ({"max_input_bytes": 10}, 6, "input_too_large"),
        ({"max_result_bytes": 1000}, 6, "result_too_large"),
        ({"max_records": 0}, 7, "request_invalid"),
    ],
)
def test_limits_in_a_request(run_engine, tmp_path, change, code, issue):
    limits = {
        "max_input_bytes": 10**6,
        "max_records": 100,
        "max_record_bytes": 4096,
        "max_result_bytes": 10**6,
        **change,
    }
    request = {
        "schema": "corrobora-autopsy/request",
        "schema_version": "1.2.0",
        "request_id": "r",
        "parser": "synthetic-demo",
        "input_path": str(FIXTURES / "sample.crbdemo"),
        "source": {
            "autopsy_content_id": 1,
            "original_name": "n",
            "original_path": "p",
            "expected_sha256": None,
        },
        "limits": limits,
        "options": {"burst_gap_seconds": 600, "created_from": None, "created_to": None},
    }
    path = tmp_path / "request.json"
    path.write_text(json.dumps(request), "utf-8")
    result = run_engine("analyze", "--request", path)
    assert result.code == code
    assert issue in [item["code"] for item in result.document["issues"]]


@pytest.mark.parametrize("text", ["", "{}", "[1]", '{"schema":"other"}'])
def test_invalid_requests(run_engine, tmp_path, text):
    path = tmp_path / "request.json"
    path.write_text(text, "utf-8")
    result = run_engine("analyze", "--request", path)
    assert (result.code, result.document["status"]) == (7, "failed")


def test_missing_input_and_unknown_parser(run_engine, tmp_path):
    missing = run_engine("analyze", "--parser", "synthetic-demo", "--input", tmp_path / "no")
    assert missing.code == 4
    unknown = run_engine("analyze", "--parser", "../x", "--input", FIXTURES / "sample.crbdemo")
    assert unknown.code == 2
    assert run_engine("analyze").code == 2


def test_validate(run_engine, tmp_path, analyze):
    path = tmp_path / "result.json"
    path.write_bytes(analyze(builder.sample()).stdout)
    assert run_engine("validate", path).document == {"errors": [], "valid": True}
    path.write_text("{}", "utf-8")
    assert run_engine("validate", path).code == 7
