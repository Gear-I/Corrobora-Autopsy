"""The checker for the Windows test disk, on a small image built by hand."""

import copy
import hashlib
import json
import struct
import sys

import mft_builder as mft
import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import check_windows_ntfs_test as checker

CLUSTER = 4096
VOLUME = 128 * 512
FOLDER = mft.IN_USE | mft.FOLDER


def times(created):
    return (created, *mft.SAME[1:])


def data_runs(clusters, first, second, size):
    """A non-resident $DATA attribute with two runs, the second one before the first."""
    half = clusters // 2
    runs = bytes([0x21, half]) + struct.pack("<h", first)
    runs += bytes([0x21, clusters - half]) + struct.pack("<h", second - first) + b"\0"
    runs = runs.ljust(16, b"\0")
    header = struct.pack("<IIBBHHH", 0x80, 64 + len(runs), 1, 0, 64, 0, 0)
    header += struct.pack("<QQHHIQQQ", 0, clusters - 1, 64, 0, 0, clusters * CLUSTER, size, size)
    return header + runs


@pytest.fixture(scope="module")
def disk():
    root = mft.reference(5, 5)
    moved = mft.T0 - 3 * mft.DAY
    records = {
        0: None,
        30: mft.record(30, mft.standard(), mft.file_name("create", root), flags=FOLDER),
        31: mft.record(31, mft.standard(), mft.file_name("a.txt", mft.reference(30, 1))),
        32: mft.record(32, mft.standard(), mft.file_name("set", root), flags=FOLDER),
        33: mft.record(
            33, mft.standard(times(moved)), mft.file_name("a.txt", mft.reference(32, 1))
        ),
    }
    size = 34 * mft.SIZE
    clusters = -(-size // CLUSTER)
    records[0] = mft.record(
        0,
        mft.standard(),
        mft.file_name("$MFT", root, namespace=mft.BOTH),
        data_runs(clusters, 40, 10, size),
    )
    table = mft.table(records)
    image = bytearray(VOLUME + 60 * CLUSTER)
    struct.pack_into("<II", image, 446 + 8, 128, 60 * 8)
    image[510:512] = b"\x55\xaa"
    image[VOLUME + 3 : VOLUME + 11] = b"NTFS    "
    struct.pack_into("<HB", image, VOLUME + 11, 512, 8)
    struct.pack_into("<Q", image, VOLUME + 48, 40)
    struct.pack_into("<b", image, VOLUME + 64, -10)
    half = clusters // 2 * CLUSTER
    for cluster, part in ((40, table[:half]), (10, table[half:])):
        start = VOLUME + cluster * CLUSTER
        image[start : start + len(part)] = part

    def case(name, path):
        window = {"start": mft.T0 - 10, "end": mft.T0 + 10}
        return {"id": name, "what": name, "files": [path], "deleted": False, "error": None} | window

    log = {
        "windows_build": "1.2",
        "edition": "Synthetic",
        "image_sha256": hashlib.sha256(image).hexdigest(),
        "cases": [case("create", "/create/a.txt"), case("set", "/set/a.txt")],
        "final_times": [
            {"path": "/create/a.txt", "created": mft.T0, "modified": mft.T0 + 1},
            {"path": "/set/a.txt", "created": moved, "modified": mft.T0 + 1},
        ],
    }
    return bytes(image), table, log


def test_mft_is_read_through_its_data_runs(disk):
    image, table, _ = disk
    assert checker.extract_mft(image) == table


def test_matching_disk_passes_and_shows_the_effect(disk):
    _, table, log = disk
    lines, problems = checker.check(table, log)
    assert problems == []
    assert "| create | equal | during the action | no |" in lines
    assert "| set | SI earlier by 3.0 days | during the action | yes |" in lines
    assert lines[-1].endswith("none")


def change_time(log):
    log["final_times"][1]["created"] += 1


def change_window(log):
    log["cases"][0]["start"] = mft.T0 + 1


def change_path(log):
    log["cases"][1]["files"] = ["/set/other.txt"]


def add_error(log):
    log["cases"][1]["error"] = "no"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (change_time, "different times"),
        (change_window, "before the action"),
        (change_path, "not found"),
        (add_error, "failed"),
    ],
)
def test_every_mismatch_is_a_problem(disk, change, message):
    _, table, log = disk
    log = copy.deepcopy(log)
    change(log)
    assert message in " ".join(checker.check(table, log)[1])


def test_command_refuses_another_image_and_practice_runs(disk, tmp_path, monkeypatch, capsys):
    image, _, log = disk
    monkeypatch.setattr(sys, "argv", ["check", str(tmp_path)])
    monkeypatch.setattr(sys.stdout, "reconfigure", lambda **_: None, raising=False)
    (tmp_path / "test.vhd").write_bytes(image)
    (tmp_path / "actions.json").write_text(json.dumps(log), "utf-8")
    assert checker.main() == 0
    assert "All checks passed." in capsys.readouterr().out
    (tmp_path / "test.vhd").write_bytes(image + b"x")
    with pytest.raises(SystemExit, match="SHA-256"):
        checker.main()
    (tmp_path / "actions.json").write_text(json.dumps({**log, "image_sha256": None}), "utf-8")
    with pytest.raises(SystemExit, match="practice"):
        checker.main()
