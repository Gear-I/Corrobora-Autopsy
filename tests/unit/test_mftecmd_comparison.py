"""The comparison with MFTECmd, on synthetic records and a table written by hand."""

import csv
import sys
from datetime import datetime, timedelta

import mft_builder as mft
import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import compare_mft_with_mftecmd as comparison

FOLDER = mft.reference(5, 5)
EARLY = (mft.T0 - 3 * mft.DAY, *mft.SAME[1:])


def written(ticks):
    """A time as MFTECmd writes it, with seven decimals."""
    moment = datetime(1601, 1, 1) + timedelta(seconds=ticks // 10**7)
    return f"{moment:%Y-%m-%d %H:%M:%S}.{ticks % 10**7:07d}"


def row(number, name, standard=mft.SAME, **changes):
    values = {
        "EntryNumber": number,
        "SequenceNumber": 1,
        "InUse": True,
        "IsDirectory": False,
        "IsAds": False,
        "ParentEntryNumber": 5,
        "ParentSequenceNumber": 5,
        "FileName": name,
        "ParentPath": ".",
    }
    for kind, times in (("0x10", standard), ("0x30", mft.SAME)):
        for column, ticks in zip(comparison.COLUMNS, times, strict=True):
            values[column + kind] = written(ticks)
    return {**values, **changes}


@pytest.fixture
def compare(tmp_path, monkeypatch, capsys):
    def run(records, rows):
        root = {"SequenceNumber": 5, "IsDirectory": True}
        rows = [row(0, "$MFT"), row(5, ".", **root), *rows]
        (tmp_path / "mft.bin").write_bytes(mft.table(records))
        with (tmp_path / "mft.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, rows[0])
            writer.writeheader()
            writer.writerows(rows)
        paths = ["--mft", str(tmp_path / "mft.bin"), "--csv", str(tmp_path / "mft.csv")]
        monkeypatch.setattr(sys, "argv", ["compare", *paths])
        code = comparison.main()
        lines = capsys.readouterr().out.splitlines()
        return code, [line for line in lines if line.startswith("MISMATCH")]

    return run


def record(number, *names, standard=EARLY):
    return mft.record(number, mft.standard(standard), *(mft.file_name(n, FOLDER) for n in names))


def test_same_results_for_a_record_at_another_position(compare):
    # The record at position 8 says that it is number 40.
    assert compare({8: record(40, "a.txt")}, [row(40, "a.txt", EARLY)]) == (0, [])


def test_two_records_with_the_same_number_are_kept_apart(compare):
    records = {8: record(9, "a.txt", standard=mft.SAME), 9: record(9, "b.txt")}
    assert compare(records, [row(9, "a.txt"), row(9, "b.txt", EARLY)]) == (0, [])
    code, mismatches = compare(records, [row(9, "a.txt"), row(9, "b.txt")])
    assert code == 1
    assert [line.split("  ")[1].split(",")[0] for line in mismatches] == [
        "SI times",
        "differs in one tool only",
    ]


def test_another_created_time_is_one_mismatch(compare):
    other = (mft.T0 - 5 * mft.DAY, *mft.SAME[1:])
    code, mismatches = compare({8: record(8, "a.txt")}, [row(8, "a.txt", other)])
    assert code == 1
    assert len(mismatches) == 1
    assert mismatches[0].startswith("MISMATCH 1  SI times")


def test_another_name_for_a_record_at_another_position_is_one_mismatch(compare):
    rows = [row(40, "a.txt", EARLY), row(40, "b.txt", EARLY)]
    code, mismatches = compare({8: record(40, "a.txt")}, rows)
    assert code == 1
    assert len(mismatches) == 1
    assert mismatches[0].startswith("MISMATCH 1  name only in MFTECmd")


def test_every_name_of_a_damaged_record_is_counted(compare):
    torn = bytearray(record(8, "a.txt", "b.txt", standard=mft.SAME))
    torn[1023] ^= 0x55
    code, mismatches = compare({8: bytes(torn)}, [row(8, "a.txt"), row(8, "b.txt")])
    assert code == 1
    assert len(mismatches) == 1
    assert mismatches[0].startswith("MISMATCH 2  name in a record that is damaged")
