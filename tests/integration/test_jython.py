"""Runs the plugin's code under real Jython, and against real Autopsy classes.

These are not end-to-end Autopsy tests: no case is opened and nothing is ingested.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import corrobora_bridge as bridge
import mft_builder as mft
import pytest
from conftest import FIXTURES, PLUGIN, ROOT, SCHEMAS

HERE = Path(__file__).parent
AUTOPSY = os.environ.get("CORROBORA_AUTOPSY_HOME")


def _jython_jar():
    if value := os.environ.get("CORROBORA_JYTHON_JAR"):
        return value
    if AUTOPSY:
        found = sorted((Path(AUTOPSY) / "autopsy" / "modules" / "ext").glob("jython*.jar"))
        return str(found[0]) if found else None
    return None


def _java():
    if AUTOPSY:
        for name in ("java.exe", "java"):
            bundled = Path(AUTOPSY) / "jre" / "bin" / name
            if bundled.is_file():
                return str(bundled)
    return shutil.which("java")


def _run(tmp_path, classpath, *arguments, options=()):
    # Autopsy's logger needs a user folder. This keeps it out of the real one.
    (tmp_path / "user" / "var" / "log").mkdir(parents=True)
    command = [
        _java(),
        f"-Dpython.cachedir={tmp_path / 'cache'}",
        f"-Dnetbeans.user={tmp_path / 'user'}",
        *options,
        "-cp",
        classpath,
        "org.python.util.jython",
        *map(str, arguments),
    ]
    return subprocess.run(command, capture_output=True, text=True, timeout=110, cwd=tmp_path)


@pytest.fixture
def plugin_copy(tmp_path):
    """Jython writes $py.class files next to its sources, so use a copy."""
    target = tmp_path / "plugin"
    shutil.copytree(PLUGIN, target, ignore=shutil.ignore_patterns("bin", "*.class", "__pycache__"))
    shutil.copy(SCHEMAS / "corrobora_schema_validator.py", target)
    return target


@pytest.mark.jython
@pytest.mark.skipif(not _jython_jar() or not _java(), reason="Jython or Java is not available")
@pytest.mark.parametrize("name", ["sample.crbdemo", "damaged.crbdemo", "$MFT"])
def test_bridge_gives_the_same_result_under_jython(run_engine, tmp_path, plugin_copy, name):
    data = FIXTURES / name
    parser = bridge.parser_for(name)
    if name == "$MFT":
        root = mft.reference(5, 5)
        early = (mft.T0 - mft.DAY - 1, *mft.SAME[1:])
        entry = mft.record(6, mft.standard(early), mft.file_name("caf\u00e9 \u65e5.txt", root))
        data = tmp_path / "evidence.bin"
        data.write_bytes(mft.table({6: entry, 7: b"BAAD" * 256}))
    sha256 = bridge.sha256_file(str(data))
    source = {
        "autopsy_content_id": 42,
        "original_name": "x.crbdemo",
        "original_path": "/x",
        "expected_sha256": sha256,
    }
    settings = bridge.load_settings(str(PLUGIN))
    request, result = tmp_path / "request.json", tmp_path / "result.json"
    bridge.write_request(str(request), "id-1", source, str(data), settings, parser)
    engine = run_engine("analyze", "--request", request)
    result.write_bytes(engine.stdout)

    done = _run(
        tmp_path,
        _jython_jar(),
        HERE / "jython_bridge_check.py",
        plugin_copy,
        SCHEMAS,
        result,
        sha256,
        engine.code,
        parser,
    )
    assert done.returncode == 0, done.stderr
    schema = json.loads((SCHEMAS / "result.schema.json").read_text("utf-8"))
    document = bridge.read_result(
        str(result), engine.code, schema, "id-1", source, settings, parser
    )
    expected = json.loads(json.dumps(list(bridge.result_items(document, "Allocated"))))
    assert json.loads(done.stdout) == expected


@pytest.mark.autopsy
@pytest.mark.skipif(not AUTOPSY, reason="CORROBORA_AUTOPSY_HOME is not set")
@pytest.mark.parametrize("as_launched", [True, False], ids=["autopsy-options", "plain-java"])
def test_plugin_against_installed_autopsy_classes(tmp_path, plugin_copy, as_launched):
    """With Autopsy's own JVM options, its ExecUtil stops the engine on Windows.

    Without them ExecUtil fails there, and the plugin's fallback has to do it.
    """
    home = Path(AUTOPSY)
    folders = [home / "autopsy" / "modules", home / "autopsy" / "modules" / "ext"]
    folders += [path for path in (home / "platform").rglob("*") if path.is_dir()]
    classpath = os.pathsep.join(str(folder / "*") for folder in folders)
    # Not sys.executable: on Windows a venv's python.exe starts a second process,
    # which the packaged engine does not do.
    python = getattr(sys, "_base_executable", None) or sys.executable
    done = _run(
        tmp_path,
        classpath,
        HERE / "jython_autopsy_check.py",
        plugin_copy,
        python,
        options=["--add-opens=java.base/java.lang=ALL-UNNAMED"] if as_launched else [],
    )
    assert "autopsy-check-ok" in done.stdout, done.stdout + done.stderr
    assert ("fallback-used" in done.stdout) == (sys.platform == "win32" and not as_launched)


def test_plugin_folder_in_the_repository_has_no_generated_files():
    names = {path.name for path in (ROOT / "plugins").rglob("*") if path.is_file()}
    assert "corrobora_schema_validator.py" not in names
    assert "engine-manifest.json" not in names
