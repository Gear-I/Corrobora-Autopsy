"""Plugin logic that runs under Jython, exercised here under Python 3."""

import json
import re

import corrobora_bridge as bridge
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
        bridge.write_request(str(request), "id-1", source, str(data), SETTINGS)
        result = run_engine("analyze", "--request", request)
        path = tmp_path / "result.json"
        path.write_bytes(result.stdout)
        return path, result.code, source

    return run


def _read(path, code, source, request_id="id-1"):
    return bridge.read_result(str(path), code, SCHEMA, request_id, source, SETTINGS)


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
        return [attrs[0][1] for _, attrs in bridge.result_items(document, "Allocated")]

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
        bridge.read_result(str(path), code, SCHEMA, "id-1", source, small)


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
