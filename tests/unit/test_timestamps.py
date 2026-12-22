from datetime import UTC, datetime, timedelta

import pytest

from corrobora_engine.utilities.timestamps import filetime_to_timestamp


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1, "1601-01-01T00:00:00.0000001Z"),
        (116_444_736_000_000_000, "1970-01-01T00:00:00.0000000Z"),  # Unix epoch
        (133_485_408_000_000_000, "2024-01-01T00:00:00.0000000Z"),
        (133_536_383_999_999_999, "2024-02-28T23:59:59.9999999Z"),  # leap-year boundary
        (133_536_384_000_000_000, "2024-02-29T00:00:00.0000000Z"),
        (2_650_467_743_999_999_999, "9999-12-31T23:59:59.9999999Z"),
    ],
)
def test_known_values(value, expected):
    result = filetime_to_timestamp(value)
    assert result.normalized_utc == expected
    assert result.original_value == str(value)


@pytest.mark.parametrize("value", [2_650_467_744_000_000_000, 2**63, 2**64 - 1])
def test_unrepresentable_dates_are_null_and_keep_the_original(value):
    result = filetime_to_timestamp(value)
    assert result.normalized_utc is None
    assert result.original_value == str(value)
    assert "9999" in result.interpretation


def test_zero_is_not_reported_as_1601():
    result = filetime_to_timestamp(0)
    assert result.normalized_utc is None
    assert "not set" in result.interpretation


@pytest.mark.parametrize("value", [-1, 2**64])
def test_out_of_range_is_rejected(value):
    with pytest.raises(ValueError):
        filetime_to_timestamp(value)


def test_every_tick_survives():
    """Neighbouring ticks stay distinct. Conversion through floats fails this."""
    base = 133_485_408_001_234_560
    texts = [filetime_to_timestamp(base + step).normalized_utc for step in range(20)]
    assert len(set(texts)) == 20
    epoch = datetime(1601, 1, 1, tzinfo=UTC)
    for step, text in enumerate(texts):
        moment = datetime.fromisoformat(text[:19] + "+00:00")
        seconds = (moment - epoch) // timedelta(seconds=1)
        assert seconds * 10**7 + int(text[20:27]) == base + step
