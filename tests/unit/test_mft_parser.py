"""The $MFT parser, on synthetic records with known contents."""

import mft_builder as mft
import pytest
from mft_builder import DAY, DOS, FOLDER, IN_USE, SAME, T0

from corrobora_engine.parsers.mft import MftParser
from corrobora_engine.provenance import SourceFile
from corrobora_engine.utilities.errors import EngineError
from corrobora_engine.utilities.limits import Limits
from corrobora_engine.utilities.options import Options

ROOT = mft.reference(5, 5)
EARLY = (T0 - 3 * DAY, *SAME[1:])


@pytest.fixture
def parse(tmp_path):
    def run(records, size=mft.SIZE, tail=b"", options=None, **limits):
        path = tmp_path / "mft.bin"
        path.write_bytes(mft.table(records, size) + tail)
        with SourceFile(path, 10**8) as source:
            outcome = MftParser().parse(source, Limits(**limits), options or Options())
        # Two rules hold for every input: full accounting, and true raw bytes.
        assert sum(count for _, count in outcome.records_by_result) == outcome.records_examined
        bursts = outcome.bursts
        count = dict(outcome.records_by_result)
        assert sum(item.files for item in bursts.entries) + bursts.files_omitted == (
            count["reported"] + count["over_limit"] + count["outside_time_range"]
        )
        data = path.read_bytes()
        for record in outcome.records:
            for item in record.fields:
                place = item.provenance
                if place.offset_reference == "source_file":
                    end = place.byte_offset + place.byte_length
                    assert data[place.byte_offset : end].hex() == item.raw_hex, item.name
        return outcome

    return run


def fields(record):
    return {item.name: item for item in record.fields}


def results(outcome):
    return {name: count for name, count in outcome.records_by_result if count}


def codes(outcome):
    return [issue.code for issue in outcome.issues]


def differing(number, name="a.txt", parent=ROOT, **options):
    return mft.record(number, mft.standard(EARLY), mft.file_name(name, parent), **options)


def test_reports_the_difference_and_exact_times(parse):
    folder = mft.record(
        30, mft.standard(), mft.file_name("Tools", ROOT), sequence=4, flags=IN_USE | FOLDER
    )
    outcome = parse({30: folder, 31: differing(31, "a.txt", mft.reference(30, 4), sequence=9)})
    assert not outcome.issues
    (record,) = outcome.records
    values = fields(record)
    assert record.record_identifier == "31-9"
    assert record.recovery_status == "active"
    assert record.provenance.byte_offset == 31 * 1024
    assert values["file_name"].parsed_value == "a.txt"
    assert values["path"].parsed_value == "/Tools/a.txt"
    assert values["parent_record"].parsed_value == 30
    assert values["name_space"].parsed_value == "Win32"
    assert values["created_difference_ticks"].parsed_value == -3 * DAY
    assert values["created_difference"].parsed_value == (
        "$STANDARD_INFORMATION is earlier by 3 days 00:00:00.0000000"
    )
    for position, label in enumerate(("created", "modified", "record_changed", "accessed")):
        assert values[f"si_{label}"].timestamp.original_value == str(EARLY[position])
        assert values[f"fn_{label}"].timestamp.original_value == str(SAME[position])
    # The last digit is lost by any conversion through a float.
    assert values["fn_created"].timestamp.normalized_utc.endswith(".1234567Z")
    assert results(outcome) == {"reported": 1, "within_tolerance": 3, "never_used": 28}


@pytest.mark.parametrize(
    ("ticks", "reported"),
    [(20_000_000, 0), (-20_000_000, 0), (20_000_001, 1), (-20_000_001, 1)],
)
def test_tolerance_is_two_seconds_in_both_directions(parse, ticks, reported):
    changed = mft.record(6, mft.standard((T0 + ticks, *SAME[1:])), mft.file_name("a", ROOT))
    assert len(parse({6: changed}).records) == reported


def test_other_times_do_not_count(parse):
    times = (T0, T0 + DAY, T0 + DAY, T0 + DAY)
    assert not parse({6: mft.record(6, mft.standard(times), mft.file_name("a", ROOT))}).records


def test_unset_created_time_is_not_a_difference(parse):
    zero = mft.record(6, mft.standard((0, 1, 1, 1)), mft.file_name("a", ROOT))
    outcome = parse({6: zero})
    assert not outcome.records
    assert results(outcome)["created_time_not_set"] == 1


def test_deleted_file_and_deleted_parent(parse):
    # Freeing a record raises its sequence number, so the reference is one behind.
    folder = mft.record(7, mft.standard(), mft.file_name("old", ROOT), sequence=3, flags=FOLDER)
    outcome = parse({7: folder, 8: differing(8, parent=mft.reference(7, 2), flags=0)})
    (record,) = outcome.records
    assert record.recovery_status == "recovered"
    assert "deleted" in record.warnings[0]
    assert fields(record)["path"].parsed_value == "/old/a.txt"


@pytest.mark.parametrize(
    ("records", "parent", "note"),
    [
        ({}, (7, 1), "cannot be read"),
        ({}, (9999, 1), "cannot be read"),
        (
            {7: mft.record(7, mft.standard(), mft.file_name("new", ROOT), sequence=6)},
            (7, 2),
            "another file",
        ),
        ({7: mft.record(7, mft.standard())}, (7, 1), "no name"),
        (
            {
                7: mft.record(
                    7,
                    mft.standard(),
                    mft.file_name("x", mft.reference(7, 1)),
                    flags=mft.IN_USE | mft.FOLDER,
                )
            },
            (7, 1),
            "loop",
        ),
        (
            # A deleted file is in the record, one sequence number later. As on a real disk.
            {7: mft.record(7, mft.standard(), mft.file_name("a.doc", ROOT), sequence=2, flags=0)},
            (7, 1),
            "not a folder",
        ),
    ],
)
def test_unknown_parent_is_shown_as_unknown(parse, records, parent, note):
    outcome = parse({**records, 8: differing(8, parent=mft.reference(*parent))})
    path = fields(outcome.records[0])["path"]
    assert path.parsed_value.startswith("/(unknown)/")
    assert note in path.warnings[0]


def test_short_names_are_ignored_and_hard_links_compared(parse):
    entry = mft.record(
        6,
        mft.standard(EARLY),
        mft.file_name("LONGNA~1.TXT", ROOT, namespace=DOS),
        mft.file_name("long name.txt", ROOT),
        mft.file_name("same.txt", ROOT, EARLY),
        mft.file_name("other.txt", ROOT),
    )
    outcome = parse({6: entry})
    names = [fields(record)["file_name"].parsed_value for record in outcome.records]
    assert names == ["long name.txt", "other.txt"]
    assert "hard links" in outcome.records[0].warnings[0]
    assert results(outcome)["reported"] == 1


@pytest.mark.parametrize("position", [7, 40])
def test_name_in_an_extension_record(parse, position):
    base = mft.record(20, mft.standard(EARLY), mft.attribute_list(), sequence=2)
    extension = mft.record(
        position, mft.filler(40), mft.file_name("far.txt", ROOT), base=mft.reference(20, 2)
    )
    outcome = parse({20: base, position: extension})
    (record,) = outcome.records
    assert record.record_identifier == "20-2"
    place = fields(record)["fn_created"].provenance
    assert place.byte_offset // mft.SIZE == position
    assert results(outcome)["extension_record"] == 1


def test_damaged_extension_record_is_reported_once_and_marks_the_file(parse):
    base = mft.record(6, mft.standard(EARLY), mft.file_name("near.txt", ROOT))
    extension = bytearray(mft.record(7, mft.file_name("far.txt", ROOT), base=mft.reference(6, 1)))
    extension[1023] ^= 1
    outcome = parse({6: base, 7: bytes(extension)})
    assert codes(outcome) == ["mft_extension_damaged", "mft_record_torn"]
    (record,) = outcome.records
    assert record.recovery_status == "damaged"


@pytest.mark.parametrize("base_exists", [True, False])
def test_malformed_name_in_an_extension_record_is_reported_where_it_is(parse, base_exists):
    base = mft.record(6, mft.standard(EARLY), mft.file_name("near.txt", ROOT))
    # The declared content is too short for a $FILE_NAME. The sector check values stay valid.
    bad = bytearray(mft.record(8, mft.file_name("far.txt", ROOT), base=mft.reference(6, 1)))
    bad[56 + 16 : 56 + 20] = (10).to_bytes(4, "little")
    outcome = parse({6: base, 8: bytes(bad)} if base_exists else {8: bytes(bad)})
    places = {issue.code: issue.byte_offset for issue in outcome.issues}
    expected = {"mft_attribute_invalid": 8 * mft.SIZE}
    if base_exists:
        expected["mft_extension_damaged"] = 6 * mft.SIZE
        assert outcome.records[0].recovery_status == "damaged"
    assert places == expected
    assert len(outcome.issues) == len(expected)


def test_missing_and_stale_extension_records(parse):
    base = mft.record(6, mft.standard(EARLY), mft.attribute_list(), sequence=5)
    stale = mft.record(7, mft.file_name("old.txt", ROOT), base=mft.reference(6, 3))
    outcome = parse({6: base, 7: stale})
    assert not outcome.records
    assert codes(outcome) == ["mft_name_not_found"]


def test_values_across_a_sector_end_are_marked(parse):
    seen = 0
    for length in range(200, 440, 8):
        entry = mft.record(
            6, mft.standard(EARLY), mft.filler(length), mft.file_name("abcdefgh.txt", ROOT)
        )
        for item in parse({6: entry}).records[0].fields:
            if item.name.startswith("fn_"):
                expected = SAME[
                    ("created", "modified", "record_changed", "accessed").index(item.name[3:])
                ]
                assert int.from_bytes(bytes.fromhex(item.raw_hex), "little") == expected
            if item.provenance.offset_reference == "derived_data":
                seen += 1
                assert item.provenance.byte_offset < mft.SIZE
                assert "MFT record 6" in item.provenance.limitation
    assert seen


def test_undecodable_name_keeps_the_raw_bytes(parse):
    outcome = parse({6: differing(6, b"\x00\xd8a\x00")})
    name = fields(outcome.records[0])["file_name"]
    assert name.parsed_value is None
    assert name.raw_hex == "00d86100"


def broken(change):
    data = bytearray(differing(6))
    change(data)
    return bytes(data)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda d: d.__setitem__(slice(0, 4), b"BAAD"), "mft_record_marked_bad"),
        (lambda d: d.__setitem__(slice(0, 4), b"JUNK"), "mft_record_signature"),
        (lambda d: d.__setitem__(1023, 0x55), "mft_record_torn"),
        (lambda d: d.__setitem__(6, 9), "mft_record_fixup_invalid"),
        (lambda d: d.__setitem__(slice(4, 6), b"\xff\xff"), "mft_record_fixup_invalid"),
        (lambda d: d.__setitem__(slice(24, 28), b"\xff\xff\xff\xff"), "mft_record_header_invalid"),
        (lambda d: d.__setitem__(20, 0), "mft_record_header_invalid"),
    ],
)
def test_damaged_records_are_reported_and_the_rest_is_read(parse, change, code):
    outcome = parse({6: broken(change), 7: differing(7)})
    assert codes(outcome) == [code]
    assert outcome.issues[0].byte_offset == 6 * mft.SIZE
    assert results(outcome)["damaged"] == 1
    assert outcome.bytes_not_parsed == mft.SIZE
    assert len(outcome.records) == 1


@pytest.mark.parametrize(
    ("offset", "value", "code"),
    [
        # The first attribute starts at 56 and is 72 bytes long; $FILE_NAME follows at 128.
        (56 + 72 + 4, 0, "mft_attribute_length_invalid"),
        (56 + 72 + 4, 0xFFFFFF00, "mft_attribute_length_invalid"),
        (56 + 72 + 16, 0xFFFFFFFF, "mft_attribute_invalid"),
        (56 + 72 + 16, 10, "mft_attribute_invalid"),
    ],
)
def test_damaged_attributes_are_reported(parse, offset, value, code):
    entry = broken(lambda d: d.__setitem__(slice(offset, offset + 4), value.to_bytes(4, "little")))
    outcome = parse({6: entry})
    assert codes(outcome) == [code]
    assert not outcome.records


def test_partly_damaged_record_is_marked(parse):
    data = bytearray(mft.record(6, mft.standard(EARLY), mft.file_name("a", ROOT), mft.filler(8)))
    data[24:28] = (int.from_bytes(data[24:28], "little") - 8).to_bytes(4, "little")
    outcome = parse({6: bytes(data)})
    assert codes(outcome) == ["mft_attributes_unterminated"]
    assert outcome.records[0].recovery_status == "damaged"


def test_partial_record_at_the_end(parse):
    outcome = parse({6: differing(6)}, tail=b"FILE" * 25)
    assert codes(outcome) == ["mft_truncated"]
    assert outcome.bytes_not_parsed == 100
    assert len(outcome.records) == 1


def test_result_limit_is_reported_with_the_number_left_out(parse):
    outcome = parse({n: differing(n) for n in range(6, 16)}, max_records=4)
    assert len(outcome.records) == 4
    assert results(outcome)["over_limit"] == 6
    assert codes(outcome) == ["record_limit_reached"]
    assert outcome.issues[0].message.startswith("6 more files")


SECOND = 10_000_000


def created_at(number, *times):
    """A file whose $FILE_NAME created times are at these seconds after T0."""
    names = [
        mft.file_name(f"{number}-{i}", ROOT, (T0 + s * SECOND, *SAME[1:]))
        for i, s in enumerate(times)
    ]
    return mft.record(number, mft.standard(EARLY), *names)


def numbers(outcome):
    return [int(record.record_identifier.split("-")[0]) for record in outcome.records]


def test_smallest_bursts_are_listed_first(parse):
    # A burst of 5, then 2, then 1, in this order of time and of record numbers.
    times = [0, 60, 120, 180, 240, 5000, 5001, 90_000]
    records = {n: created_at(n, s) for n, s in enumerate(times, 6)}
    outcome = parse(records, max_records=5)
    assert numbers(outcome) == [13, 11, 12, 6, 7]
    assert [(b.files, b.listed) for b in outcome.bursts.entries] == [(5, 2), (2, 2), (1, 1)]
    assert results(outcome)["over_limit"] == 3
    assert "smallest bursts" in outcome.issues[0].message
    values = fields(outcome.records[1])
    assert values["burst_files"].parsed_value == 2
    assert (
        values["burst_start"].parsed_value
        == fields(outcome.records[1])["fn_created"].timestamp.normalized_utc
    )


@pytest.mark.parametrize(("gap", "sizes"), [(599, [1, 1]), (600, [2])])
def test_a_longer_pause_starts_a_new_burst(parse, gap, sizes):
    records = {6: created_at(6, 0), 7: created_at(7, 600)}
    outcome = parse(records, options=Options(burst_gap_seconds=gap))
    assert [item.files for item in outcome.bursts.entries] == sizes


def test_a_file_with_several_names_is_in_one_burst(parse):
    outcome = parse({6: created_at(6, 50_000, 0), 7: created_at(7, 1)})
    assert [item.files for item in outcome.bursts.entries] == [2]
    assert numbers(outcome) == [6, 6, 7]


def test_order_does_not_depend_on_the_position_in_the_file(parse):
    times = [0, 9000, 1, 9001, 2, 50_000]
    one = parse({n: created_at(n, s) for n, s in enumerate(times, 6)})
    two = parse({n: created_at(n, s) for n, s in enumerate(reversed(times), 6)})
    assert [(b.first, b.last, b.files) for b in one.bursts.entries] == [
        (b.first, b.last, b.files) for b in two.bursts.entries
    ]


def test_time_range_includes_both_ends(parse):
    moment = fields(parse({6: created_at(6, 10)}).records[0])["fn_created"].timestamp
    options = Options(created_from=moment.normalized_utc, created_to=moment.normalized_utc)
    outcome = parse({n: created_at(n, n) for n in range(6, 15)}, options=options)
    assert numbers(outcome) == [10]
    assert results(outcome)["outside_time_range"] == 8
    assert not outcome.issues
    assert [(b.files, b.listed) for b in outcome.bursts.entries] == [(9, 1)]


def test_a_large_burst_can_be_listed_completely_in_steps(parse):
    records = {n: created_at(n, n // 2) for n in range(6, 31)}
    seen, start = set(), "1601-01-01T00:00:00Z"
    for _ in range(20):
        outcome = parse(records, options=Options(created_from=start), max_records=4)
        seen.update(numbers(outcome))
        if not outcome.issues:
            break
        start = outcome.issues[0].message.split()[-1].rstrip(".")
    assert seen == set(records)


def test_equal_times_above_the_limit_say_so(parse):
    options = Options(created_from="1601-01-01T00:00:00Z")
    outcome = parse({n: created_at(n, 0) for n in range(6, 12)}, options=options, max_records=4)
    assert "Raise the limit" in outcome.issues[0].message


def test_too_many_bursts_are_reported(parse, monkeypatch):
    monkeypatch.setattr("corrobora_engine.parsers.mft._MAX_BURSTS", 2)
    outcome = parse({n: created_at(n, 9000 * n) for n in range(6, 11)})
    assert (outcome.bursts.bursts_omitted, outcome.bursts.files_omitted) == (3, 3)
    assert codes(outcome) == ["burst_limit_reached"]


@pytest.mark.parametrize(
    "options",
    [
        {"burst_gap_seconds": 0},
        {"burst_gap_seconds": True},
        {"created_from": "2024-13-01T00:00:00Z"},
        {"created_from": "2024-01-01"},
        {"created_from": "2024-01-01T00:00:00+01:00"},
        {"created_to": "1600-12-31T23:59:59Z"},
        {"created_from": "2024-01-02T00:00:00Z", "created_to": "2024-01-01T00:00:00Z"},
    ],
)
def test_wrong_options_are_refused(options):
    with pytest.raises(EngineError) as caught:
        Options(**options)
    assert caught.value.code == "invalid_option"


def test_option_times_are_exact():
    assert Options(created_from="2024-01-01T00:00:00.1234567Z").range_ticks == (
        133_485_408_001_234_567,
        None,
    )


def test_many_equal_problems_are_counted(parse):
    outcome = parse({n: b"JUNK" * 256 for n in range(6, 126)})
    assert len(outcome.issues) == 51
    assert outcome.issues[-1].message.startswith("120 records in total")


def test_4096_byte_records(parse):
    entry = differing(6, size=4096)
    assert len(parse({6: entry}, size=4096).records) == 1


@pytest.mark.parametrize("data", [b"", b"FILE", bytes(4096), b"CRBDEMO1" * 500])
def test_other_files_are_refused(tmp_path, data):
    path = tmp_path / "x"
    path.write_bytes(data)
    with SourceFile(path, 10**6) as source:
        assert not MftParser().matches(source)
        with pytest.raises(EngineError) as caught:
            MftParser().parse(source, Limits(), Options())
    assert caught.value.code == "unsupported_format"


def test_random_damage_never_crashes_the_parser(parse):
    import random

    chooser = random.Random(1)  # noqa: S311
    clean = {n: differing(n, f"file{n}.txt") for n in range(6, 26)}
    for _ in range(150):
        damaged = {}
        for number, data in clean.items():
            data = bytearray(data)
            for _ in range(chooser.randrange(4)):
                # Leave the sector check values alone, so the damage gets past them.
                data[chooser.randrange(4, 500)] = chooser.randrange(256)
            damaged[number] = bytes(data)
        parse(damaged)
