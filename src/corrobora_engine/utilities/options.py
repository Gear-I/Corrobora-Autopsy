"""Choices the examiner makes about what to list. They never change a value."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from corrobora_engine.utilities.errors import EngineError, ExitCode
from corrobora_engine.utilities.timestamps import datetime_to_filetime

MAX_GAP_SECONDS = 31_536_000
_UTC = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,7}))?Z")


def _ticks(name: str, value: str | None) -> int | None:
    if value is None:
        return None
    match = _UTC.fullmatch(value)
    try:
        if match is None:
            raise ValueError
        moment = datetime.fromisoformat(match[1]).replace(tzinfo=UTC)
        return datetime_to_filetime(moment, int((match[2] or "").ljust(7, "0")))
    except ValueError as error:
        raise EngineError(
            "invalid_option",
            f"{name} must be a UTC time from 1601 on, like 2024-01-31T13:45:00.1234567Z.",
            ExitCode.USAGE,
        ) from error


@dataclass(frozen=True)
class Options:
    burst_gap_seconds: int = 600
    created_from: str | None = None
    created_to: str | None = None

    def __post_init__(self) -> None:
        gap = self.burst_gap_seconds
        if type(gap) is not int or not 1 <= gap <= MAX_GAP_SECONDS:
            raise EngineError(
                "invalid_option",
                f"burst_gap_seconds must be an integer from 1 to {MAX_GAP_SECONDS}",
                ExitCode.USAGE,
            )
        first, last = self.range_ticks
        if first is not None and last is not None and first > last:
            raise EngineError(
                "invalid_option", "created_from is later than created_to.", ExitCode.USAGE
            )

    @property
    def range_ticks(self) -> tuple[int | None, int | None]:
        """The time range as FILETIME values. Both ends are included."""
        return _ticks("created_from", self.created_from), _ticks("created_to", self.created_to)

    @property
    def has_range(self) -> bool:
        return self.created_from is not None or self.created_to is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "burst_gap_seconds": self.burst_gap_seconds,
            "created_from": self.created_from,
            "created_to": self.created_to,
        }
