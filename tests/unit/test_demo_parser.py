import struct

import demo_builder as builder
import pytest


def _codes(document):
    return [issue["code"] for issue in document["issues"]]


def test_values_match_the_builder(analyze):
    data, placed = builder.build(builder.SAMPLE_ITEMS)
    result = analyze(data)
    assert result.code == 0
    document = result.document
    assert document["status"] == "complete"
    assert document["parser"]["synthetic"] is True
    assert len(document["records"]) == len(placed)
    for record, expected in zip(document["records"], placed, strict=True):
        fields = {field["name"]: field for field in record["fields"]}
        assert fields["record_id"]["parsed_value"] == expected.record_id
        assert fields["label"]["parsed_value"] == expected.label
        assert fields["timestamp"]["timestamp"]["original_value"] == str(expected.filetime)
        assert record["provenance"]["byte_offset"] == expected.offset
        assert record["provenance"]["byte_length"] == expected.length
    assert [r["recovery_status"] for r in document["records"]] == [
        "active",
        "active",
        "recovered",
        "active",
    ]


def test_offsets_point_at_the_actual_source_bytes(analyze):
    data = builder.sample()
    checked = 0
    for record in analyze(data).document["records"]:
        for field in record["fields"]:
            place = field["provenance"]
            assert place["offset_reference"] == "source_file"
            start = place["byte_offset"]
            raw = data[start : start + place["byte_length"]]
            assert raw.hex() == field["raw_hex"]
            if field["name"] == "label":
                assert raw.decode("utf-16-le") == field["parsed_value"]
            elif field["name"] == "timestamp":
                original = field["timestamp"]["original_value"]
                assert struct.unpack("<Q", raw)[0] == int(original)
            else:
                assert struct.unpack("<I", raw)[0] == field["parsed_value"]
            checked += 1
    assert checked == 12


def test_empty_container_is_complete(analyze):
    result = analyze(builder.header(0))
    assert (result.code, result.document["records"]) == (0, [])


def test_crc_mismatch_keeps_the_record_and_flags_it(analyze):
    data = bytearray(builder.build(builder.SAMPLE_ITEMS[:1])[0])
    data[-1] ^= 0xFF
    result = analyze(bytes(data))
    assert result.code == 3
    assert result.document["records"][0]["recovery_status"] == "damaged"
    assert _codes(result.document) == ["record_crc_mismatch"]


def test_nothing_after_damage_is_lost_silently(analyze):
    data = builder.damaged_sample()
    document = analyze(data).document
    assert document["status"] == "partial"
    parsed = sum(record["provenance"]["byte_length"] for record in document["records"])
    unparsed = document["statistics"]["bytes_not_parsed"]
    assert builder.HEADER_SIZE + parsed + unparsed == len(data)
    assert "record_magic_invalid" in _codes(document)
    assert "record_count_mismatch" in _codes(document)


@pytest.mark.parametrize("length", [0, 27, 57, 59, 0x7FFFFFFF, 0xFFFFFFFF])
def test_invalid_record_lengths_stop_safely(analyze, length):
    data = bytearray(builder.build(builder.SAMPLE_ITEMS[:1])[0])
    struct.pack_into("<I", data, builder.HEADER_SIZE + 4, length)
    result = analyze(bytes(data))
    assert result.code == 3
    assert result.document["records"] == []
    assert "record_length_invalid" in _codes(result.document)


def test_truncation_at_every_byte_is_reported(tmp_path):
    from corrobora_engine.parsers import get_parser
    from corrobora_engine.provenance import SourceFile
    from corrobora_engine.utilities.errors import EngineError
    from corrobora_engine.utilities.limits import Limits
    from corrobora_engine.utilities.options import Options

    data = builder.build(builder.SAMPLE_ITEMS[:2])[0]
    path = tmp_path / "cut.crbdemo"
    for size in range(len(data)):
        path.write_bytes(data[:size])
        with SourceFile(path, 10**6) as source:
            if size < builder.HEADER_SIZE:
                with pytest.raises(EngineError):
                    get_parser("synthetic-demo").parse(source, Limits(), Options())
            else:
                assert get_parser("synthetic-demo").parse(source, Limits(), Options()).issues


def test_trailing_bytes_are_reported(analyze):
    document = analyze(builder.sample() + b"\0" * 5).document
    assert document["statistics"]["bytes_not_parsed"] == 5


def test_undecodable_label_is_null_not_substituted(analyze):
    raw = builder.header(1) + builder.record(9, b"\x00\xd8", 1)  # lone surrogate
    document = analyze(raw).document
    label = document["records"][0]["fields"][1]
    assert label["parsed_value"] is None
    assert label["raw_hex"] == "00d8"
    assert "label_not_decodable" in _codes(document)


def test_unknown_state_and_reserved_bytes_are_reported(analyze):
    raw = builder.header(1, reserved=7) + builder.record(1, b"", 1, state=9)
    document = analyze(raw).document
    assert document["records"][0]["recovery_status"] == "not_determined"
    assert _codes(document) == ["reserved_not_zero", "record_state_unknown"]


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "unsupported_format"),
        (b"CRBDEMO1", "unsupported_format"),
        (b"MZ" + b"\0" * 64, "unsupported_format"),
        (builder.header(0, version=2), "unsupported_version"),
    ],
)
def test_unsupported_input(analyze, data, code):
    result = analyze(data)
    assert result.code == 4
    assert result.document["status"] == "failed"
    assert _codes(result.document) == [code]
