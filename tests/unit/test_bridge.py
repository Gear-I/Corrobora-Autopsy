"""Plugin logic that runs under Jython, exercised here under Python 3."""

import hashlib
import json
import re

import corrobora_bridge as bridge
import mft_builder as mft
import pytest
from conftest import FIXTURES, PLUGIN, SCHEMAS

SCHEMA = json.loads((SCHEMAS / "result.schema.json").read_text("utf-8"))
SETTINGS = bridge.load_settings(str(PLUGIN))


def _source(sha256):
    return {
        "autopsy_content_id": 42,
        "original_name": "x.crbdemo",
        "original_path": "/img_a/vol_vol2/x.crbdemo",
        "expected_sha256": sha256,
    }


@pytest.fixture
def exchange(run_engine, tmp_path):
    """Run one request the way the plugin does."""

    def run(name="sample.crbdemo", sha256=None):
        data = FIXTURES / name
        source = _source(sha256 or bridge.sha256_file(str(data)))
        request = tmp_path / "request.json"
        bridge.write_request(str(request), "id-1", source, str(data), SETTINGS, "synthetic-demo")
        result = run_engine("analyze", "--request", request)
        path = tmp_path / "result.json"
        path.write_bytes(result.stdout)
        return path, result.code, source

    return run


def _read(path, code, source, request_id="id-1"):
    return bridge.read_result(
        str(path), code, SCHEMA, request_id, source, SETTINGS, "synthetic-demo"
    )


def test_round_trip(exchange):
    document = _read(*exchange())
    items = list(bridge.result_items(document, "Allocated"))
    assert len(items) == 4
    for (type_name, display), attributes in items:
        assert type_name == "CORROBORA_SYNTHETIC_DEMO"
        assert "SYNTHETIC" in display
        values = dict(attributes)
        assert "SYNTHETIC" in values["TSK_COMMENT"]
        assert values["CORROBORA_SOURCE_SHA256"] == document["source"]["sha256"]
        assert set(values) <= set(bridge.ATTRIBUTE_TYPES)
        for name, value in attributes:
            kind = bridge.ATTRIBUTE_TYPES[name][0]
            assert isinstance(value, int if kind == "long" else str), name


def test_partial_results_import_records_and_issues(exchange):
    path, code, source = exchange("damaged.crbdemo")
    assert code == 3
    items = list(bridge.result_items(_read(path, code, source), "Allocated"))
    assert [kind[0] for kind, _ in items].count("CORROBORA_SYNTHETIC_DEMO") == 2
    assert [kind[0] for kind, _ in items].count("CORROBORA_PROCESSING_ISSUE") == 3


def test_keys_are_repeatable_and_distinct(exchange):
    def keys():
        document = _read(*exchange("damaged.crbdemo"))
        return [bridge.key_of(attrs) for _, attrs in bridge.result_items(document, "Allocated")]

    first = keys()
    assert first == keys()
    assert len(set(first)) == len(first)


def test_wrong_hash_stops_everything(exchange):
    path, code, source = exchange(sha256="0" * 64)
    assert code == 5
    with pytest.raises(bridge.BridgeError) as caught:
        _read(path, code, source)
    assert caught.value.code == "engine_sha256_mismatch"


def test_results_that_do_not_fit_the_request_are_refused(exchange):
    path, code, source = exchange()
    with pytest.raises(bridge.BridgeError):
        _read(path, code, source, request_id="other")
    with pytest.raises(bridge.BridgeError):
        _read(path, code, dict(source, autopsy_content_id=43))
    for wrong in (1, 3, -1, 137):
        with pytest.raises(bridge.BridgeError):
            _read(path, wrong, source)


@pytest.mark.parametrize("payload", [b"", b"{}", b"[]", b"not json", b"\xff\xfe", b"null"])
def test_malformed_output_is_refused(tmp_path, payload):
    path = tmp_path / "result.json"
    path.write_bytes(payload)
    with pytest.raises(bridge.BridgeError) as caught:
        _read(path, 0, _source("0" * 64))
    assert caught.value.code == "result_invalid"


def test_oversized_output_is_refused(exchange):
    path, code, source = exchange()
    small = dict(SETTINGS, max_result_bytes=100)
    with pytest.raises(bridge.BridgeError):
        bridge.read_result(str(path), code, SCHEMA, "id-1", source, small, "synthetic-demo")


def test_nul_characters_are_made_visible():
    assert bridge._visible("a\x00b") == "a\\0b"


# Cleanup ------------------------------------------------------------------


def test_cleanup_removes_only_known_files(tmp_path):
    work = tmp_path / "corrobora-1"
    work.mkdir()
    for name in bridge._WORK_FILES:
        (work / name).write_bytes(b"x")
    bridge.clean_work_dir(str(tmp_path), str(work))
    assert not work.exists()
    assert tmp_path.exists()


def test_cleanup_waits_for_a_file_that_is_briefly_locked(tmp_path, monkeypatch):
    work = tmp_path / "corrobora-1"
    work.mkdir()
    (work / "result.json").write_bytes(b"x")
    real_remove = bridge.os.remove
    failures = [PermissionError(), PermissionError()]

    def remove(path):
        if failures:
            raise failures.pop()
        real_remove(path)

    monkeypatch.setattr(bridge.os, "remove", remove)
    monkeypatch.setattr(bridge, "_CLEANUP_WAIT_SECONDS", 0)
    bridge.clean_work_dir(str(tmp_path), str(work))
    assert not work.exists()


def test_cleanup_leaves_unexpected_content_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "_CLEANUP_WAIT_SECONDS", 0)
    work = tmp_path / "corrobora-1"
    (work / "sub").mkdir(parents=True)
    (work / "sub" / "keep").write_bytes(b"x")
    with pytest.raises(bridge.BridgeError) as caught:
        bridge.clean_work_dir(str(tmp_path), str(work))
    assert caught.value.code == "cleanup_failed"
    assert (work / "sub" / "keep").exists()


def test_cleanup_refuses_other_folders(tmp_path):
    base = tmp_path / "base"
    outside = tmp_path / "corrobora-outside"
    for folder in (base, outside, base / "other"):
        folder.mkdir()
    (outside / "evidence.bin").write_bytes(b"x")
    escapes = (outside, base, base / "other", base / ".." / "corrobora-outside")
    for target in escapes:
        with pytest.raises(bridge.BridgeError) as caught:
            bridge.clean_work_dir(str(base), str(target))
        assert caught.value.code == "cleanup_refused"
    assert (outside / "evidence.bin").exists()


def test_cleanup_does_not_follow_a_linked_folder(tmp_path):
    base = tmp_path / "base"
    outside = tmp_path / "corrobora-outside"
    base.mkdir()
    outside.mkdir()
    (outside / "evidence.bin").write_bytes(b"x")
    link = base / "corrobora-link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    with pytest.raises(bridge.BridgeError):
        bridge.clean_work_dir(str(base), str(link))
    assert (outside / "evidence.bin").exists()


# Installation checks --------------------------------------------------------


@pytest.fixture
def installed(tmp_path):
    root = tmp_path / "bin" / "linux-x64"
    (root / "lib").mkdir(parents=True)
    (root / "engine").write_bytes(b"program")
    (root / "engine").chmod(0o755)
    (root / "lib" / "a").write_bytes(b"library")
    files = {name: bridge.sha256_file(str(root / name)) for name in ("engine", "lib/a")}
    manifest = {"executable": "engine", "files": files}
    (root / "engine-manifest.json").write_text(json.dumps(manifest), "utf-8")
    return tmp_path, root


def test_intact_engine_is_accepted(installed):
    plugin, root = installed
    assert bridge.locate_engine(str(plugin), "linux-x64") == str(root / "engine")


@pytest.mark.parametrize("damage", ["changed", "missing", "added"])
def test_altered_engine_is_refused(installed, damage):
    plugin, root = installed
    if damage == "changed":
        (root / "lib" / "a").write_bytes(b"other")
    elif damage == "missing":
        (root / "lib" / "a").unlink()
    else:
        (root / "lib" / "b").write_bytes(b"extra")
    with pytest.raises(bridge.BridgeError) as caught:
        bridge.locate_engine(str(plugin), "linux-x64")
    assert caught.value.code == "engine_files_differ"


def test_missing_engine_and_platforms(tmp_path):
    with pytest.raises(bridge.BridgeError) as caught:
        bridge.locate_engine(str(tmp_path), "linux-x64")
    assert caught.value.code == "engine_missing"
    assert bridge.platform_name(True, False, "amd64") == "windows-x64"
    assert bridge.platform_name(False, True, "amd64") == "linux-x64"
    for arguments in ((True, False, "aarch64"), (False, False, "x86_64")):
        with pytest.raises(bridge.BridgeError):
            bridge.platform_name(*arguments)


@pytest.mark.parametrize(
    "change", [{"max_records": 0}, {"max_records": True}, {"max_records": "1"}, {"extra": 1}]
)
def test_invalid_settings_are_refused(tmp_path, change):
    (tmp_path / "config").mkdir()
    path = tmp_path / "config" / "plugin.json"
    path.write_text(json.dumps({**SETTINGS, **change}), "utf-8")
    with pytest.raises(bridge.BridgeError):
        bridge.load_settings(str(tmp_path))


def test_autopsy_loader_finds_exactly_one_factory():
    """Autopsy scans each line of each .py file for factory classes."""
    found = []
    for path in PLUGIN.glob("*.py"):
        for line in path.read_text("utf-8").splitlines():
            if line.startswith("class ") and re.search("IngestModuleFactory", line):
                found.append(line[6 : line.index("(")])
    assert found == ["CorroboraArtifactAnalyzerFactory"]


def test_plugin_never_uses_a_shell_or_writes_to_the_case_database():
    text = "".join(path.read_text("utf-8") for path in PLUGIN.glob("*.py"))
    for forbidden in (
        "os.system",
        "shell=True",
        "Runtime.getRuntime",
        "cmd.exe",
        "executeUpdate",
        "executeInsertOrUpdate",
        "getConnection",
    ):
        assert forbidden not in text


# $MFT ------------------------------------------------------------------------


@pytest.fixture
def mft_document(run_engine, tmp_path):
    root = mft.reference(5, 5)
    early = (mft.T0 - 15_000_000 * 60, *mft.SAME[1:])
    data = tmp_path / "evidence.bin"
    data.write_bytes(
        mft.table(
            {
                6: mft.record(6, mft.standard(early), mft.file_name("a.txt", root)),
                7: mft.record(7, mft.standard(mft.SAME), mft.file_name("b.txt", root, early)),
                8: b"BAAD" * 256,
            }
        )
    )
    source = {**_source(bridge.sha256_file(str(data))), "original_name": "$MFT"}
    request = tmp_path / "request.json"
    bridge.write_request(str(request), "id-1", source, str(data), SETTINGS, "ntfs-mft")
    result = run_engine("analyze", "--request", request)
    path = tmp_path / "result.json"
    path.write_bytes(result.stdout)
    return bridge.read_result(str(path), result.code, SCHEMA, "id-1", source, SETTINGS, "ntfs-mft")


def test_parser_is_chosen_by_name():
    assert bridge.parser_for("$MFT") == "ntfs-mft"
    assert bridge.parser_for("X.CRBDEMO") == "synthetic-demo"
    for name in ("$MFTMirr", "$mft", "MFT", "a.txt", "$MFT.txt"):
        assert bridge.parser_for(name) is None


def test_mft_results_become_artifacts(mft_document):
    items = list(bridge.result_items(mft_document, "Allocated"))
    assert [kind[0] for kind, _ in items] == [
        "CORROBORA_MFT_SUMMARY",
        "CORROBORA_MFT_BURST",
        "CORROBORA_MFT_CREATED_DIFFERENCE",
        "CORROBORA_MFT_CREATED_DIFFERENCE",
        "CORROBORA_PROCESSING_ISSUE",
    ]
    for _, attributes in items:
        assert len(dict(attributes)) == len(attributes)
        for name, value in attributes:
            kind = bridge.ATTRIBUTE_TYPES[name][0]
            assert isinstance(value, int if kind == "long" else str), name
    summary, burst, first, second, issue = (dict(attributes) for _, attributes in items)
    assert summary["CORROBORA_MFT_RECORDS_EXAMINED"] == 9
    assert summary["CORROBORA_MFT_FILES_REPORTED"] == 2
    assert "damaged, not parsed: 1" in summary["TSK_COMMENT"]
    assert (burst["CORROBORA_MFT_BURST_FILES"], burst["CORROBORA_MFT_BURST_LISTED"]) == (2, 2)
    assert "600 s" in burst["CORROBORA_MFT_SETTINGS"]
    assert first["CORROBORA_MFT_BURST_FILES"] == 2
    assert first["CORROBORA_MFT_PATH"] == "/b.txt"
    first, second = second, first
    assert first["CORROBORA_MFT_PATH"] == "/a.txt"
    assert first["CORROBORA_MFT_DIFFERENCE_SECONDS"] == -90
    assert second["CORROBORA_MFT_DIFFERENCE_SECONDS"] == 90
    assert "not a sign of manipulation" in first["TSK_COMMENT"]
    assert issue["CORROBORA_PARSER"].startswith("ntfs-mft")


def test_useful_columns_come_first_and_the_key_last(mft_document, exchange):
    documents = (mft_document, _read(*exchange("damaged.crbdemo")))
    items = [item for d in documents for item in bridge.result_items(d, "Allocated")]
    names = {kind[0]: [name for name, _ in attributes] for kind, attributes in items}
    assert {kind: found[:3] for kind, found in names.items()} == {
        "CORROBORA_MFT_SUMMARY": [
            "CORROBORA_MFT_RECORDS_EXAMINED",
            "CORROBORA_MFT_FILES_REPORTED",
            "TSK_COMMENT",
        ],
        "CORROBORA_MFT_BURST": [
            "CORROBORA_MFT_BURST_FILES",
            "CORROBORA_MFT_BURST_START",
            "CORROBORA_MFT_BURST_END",
        ],
        "CORROBORA_MFT_CREATED_DIFFERENCE": [
            "CORROBORA_MFT_PATH",
            "CORROBORA_MFT_DIFFERENCE",
            "CORROBORA_MFT_SI_CREATED",
        ],
        "CORROBORA_SYNTHETIC_DEMO": [
            "CORROBORA_RECORD_LABEL",
            "CORROBORA_TIME_UTC",
            "TSK_COMMENT",
        ],
        "CORROBORA_PROCESSING_ISSUE": [
            "CORROBORA_ISSUE_SEVERITY",
            "TSK_COMMENT",
            "CORROBORA_ISSUE_CODE",
        ],
    }
    assert {found[-1] for found in names.values()} == {"CORROBORA_RECORD_KEY"}


def test_keys_are_those_of_cases_made_before_the_columns_moved(mft_document, exchange, monkeypatch):
    """Other keys would add every result a second time when an older case is run again."""
    monkeypatch.setattr(bridge, "PLUGIN_VERSION", "0.3.0")
    keys = []
    for document in (mft_document, _read(*exchange("damaged.crbdemo"))):
        document["engine"]["version"] = "0.3.0"
        document["parser"]["version"] = "1.0.0"
        keys += [bridge.key_of(attrs) for _, attrs in bridge.result_items(document, "Allocated")]
    # Calculated with the plugin as it was before the change.
    assert hashlib.sha256("".join(keys).encode()).hexdigest() == (
        "729aa82e020eb173758d024d943823a5076a3a002094514cc2425f5180080a89"
    )


def test_closing_message_says_when_results_are_incomplete():
    counts = dict.fromkeys(("old records", "new issues", "old issues", "failed", "not recorded"), 0)
    counts["new records"] = 8
    problems, subject, details = bridge.closing_message(120, 2, 0, counts, True)
    assert problems and subject == "Cancelled: results are incomplete"
    assert "after 2 of 120 files" in details and "Records added: 8." in details
    assert bridge.closing_message(2, 2, 0, counts, False)[:2] == (False, "Finished")
    for problem in ("new issues", "failed"):
        found = bridge.closing_message(2, 2, 0, {**counts, problem: 1}, False)
        assert found[:2] == (True, "Finished with problems")
    assert bridge.closing_message(2, 2, 1, counts, False)[0]
    assert "could not be added" not in details
    lost = bridge.closing_message(2, 2, 0, {**counts, "failed": 1, "not recorded": 1}, False)
    assert lost[0] and "Failures that could not be added to the case: 1." in lost[2]
    assert "drive" not in lost[2]
    full = bridge.closing_message(2, 2, 0, {**counts, "failed": 1, "not recorded": 1}, False, True)
    assert "The drive with the case is full." in full[2]


def test_room_is_needed_for_the_copy_and_the_result():
    settings = {"max_result_bytes": 100}
    assert bridge.has_room(50, 150, settings)
    assert not bridge.has_room(50, 149, settings)


def test_repeated_runs_are_counted_like_the_first(mft_document):
    kinds = [bridge.counted_as(kind[0]) for kind, _ in bridge.result_items(mft_document, "x")]
    assert kinds == [None, None, "records", "records", "issues"]
    assert bridge.counted_as(bridge.RECORD_TYPE[0]) == "records"


def test_every_result_category_has_a_description():
    from corrobora_engine.parsers import mft as parser

    assert set(parser._RESULTS) == set(bridge._MFT_RESULTS)


def test_result_of_another_parser_is_refused(exchange):
    path, code, source = exchange()
    with pytest.raises(bridge.BridgeError, match="unexpected parser"):
        bridge.read_result(str(path), code, SCHEMA, "id-1", source, SETTINGS, "ntfs-mft")


def test_results_must_account_for_every_record(mft_document):
    mft_document["statistics"]["records_examined"] += 1
    assert bridge.contract.result_rule_errors(mft_document) == [
        "the results do not account for every examined record"
    ]


def test_bursts_must_account_for_every_file(mft_document):
    mft_document["bursts"]["entries"][0]["files"] += 1
    assert bridge.contract.result_rule_errors(mft_document) == [
        "the bursts do not account for every file that differs"
    ]


def test_a_time_range_is_stated_and_adds_no_burst_entries(mft_document):
    mft_document["options"]["created_from"] = "2024-01-01T00:00:00Z"
    items = list(bridge.result_items(mft_document, "Allocated"))
    assert "CORROBORA_MFT_BURST" not in [kind[0] for kind, _ in items]
    summary = dict(items[0][1])
    assert "from 2024-01-01T00:00:00Z to the end" in summary["CORROBORA_MFT_SETTINGS"]
    assert "without a time range" in summary["TSK_COMMENT"]


@pytest.mark.parametrize(
    "change",
    [
        {"mft_burst_gap_seconds": 0},
        {"mft_created_from": "yesterday"},
        {"mft_created_from": 5},
        {"mft_created_from": "2024-01-02T00:00:00Z", "mft_created_to": "2024-01-01T00:00:00Z"},
        {"mft_created_from": "2024-01-01T00:00:00.2Z", "mft_created_to": "2024-01-01T00:00:00.1Z"},
    ],
)
def test_wrong_mft_settings_are_refused(tmp_path, change):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "plugin.json").write_text(json.dumps({**SETTINGS, **change}), "utf-8")
    with pytest.raises(bridge.BridgeError):
        bridge.load_settings(str(tmp_path))
