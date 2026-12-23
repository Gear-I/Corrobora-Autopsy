"""Timestamp conversion using integer arithmetic only.

Floating point cannot hold a present-day FILETIME exactly, so converting
through floats silently changes the value.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from corrobora_engine.models import Timestamp

_FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=UTC)
_TICKS_PER_SECOND = 10_000_000
_UINT64_MAX = 2**64 - 1


def datetime_to_filetime(moment: datetime, ticks: int) -> int:
    """Convert a UTC time in whole seconds, plus 100 ns ticks, to a FILETIME."""
    seconds = (moment - _FILETIME_EPOCH) // timedelta(seconds=1)
    if seconds < 0:
        raise ValueError("a FILETIME cannot be before 1601")
    return seconds * _TICKS_PER_SECOND + ticks


def filetime_to_timestamp(value: int) -> Timestamp:
    """Convert a FILETIME (100 ns ticks since 1601-01-01 UTC) at full precision."""
    if not 0 <= value <= _UINT64_MAX:
        raise ValueError("a FILETIME is an unsigned 64-bit integer")

    normalized: str | None = None
    if value == 0:
        interpretation = "Zero FILETIME, read as 'not set'. It is not the date 1601-01-01."
    else:
        seconds, ticks = divmod(value, _TICKS_PER_SECOND)
        try:
            moment = _FILETIME_EPOCH + timedelta(seconds=seconds)
        except OverflowError:
            interpretation = "FILETIME is past the year 9999 and has no usable UTC date."
        else:
            # isoformat() zero-pads the year on every platform; strftime does not.
            normalized = f"{moment.replace(tzinfo=None).isoformat()}.{ticks:07d}Z"
            interpretation = "FILETIME read as UTC. No clock-skew or time-zone correction applied."

    return Timestamp(
        original_value=str(value),
        original_encoding="FILETIME",
        normalized_utc=normalized,
        precision="100ns",
        interpretation=interpretation,
    )
