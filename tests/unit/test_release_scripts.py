"""The scripts that make the release files."""

import sys

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import build_engine
import make_test_kit
import package_plugin


def test_windows_libraries_picked_up_by_chance_are_removed(tmp_path):
    internal = tmp_path / "_internal"
    internal.mkdir()
    kept = ("python312.dll", "VCRUNTIME140.dll", "select.pyd", "unicodedata.pyd")
    for name in (*kept, "ucrtbase.dll", "api-ms-win-crt-heap-l1-1-0.dll", "base_library.zip"):
        (internal / name).write_bytes(b"")
    build_engine.check_windows_libraries(tmp_path)
    assert {path.name for path in internal.iterdir()} == {*kept, "base_library.zip"}


def test_an_unknown_library_stops_the_build(tmp_path):
    (tmp_path / "other.dll").write_bytes(b"")
    with pytest.raises(SystemExit, match=r"other\.dll"):
        build_engine.check_windows_libraries(tmp_path)


def test_every_packaged_document_exists():
    assert all((ROOT / name).is_file() for name in package_plugin.DOCUMENTS)


def test_the_test_kit_has_every_file_of_the_window_test():
    kit = make_test_kit.contents()
    assert {name for name in kit if name.startswith("1-demo/")} == {
        "1-demo/sample.crbdemo",
        "1-demo/damaged.crbdemo",
        "1-demo/invalid.crbdemo",
    }
    assert sum(name.startswith("2-cancel/") for name in kit) == 120
    assert {"WINDOW_TEST.md", "make_windows_ntfs_test.ps1", "LICENSE"} <= set(kit)
