"""Processing limits that bound the work done on untrusted input."""

from __future__ import annotations

from dataclasses import dataclass, fields

from corrobora_engine.utilities.errors import EngineError, ExitCode

# Hard ceilings: configuration can lower a limit but never go past these.
_CEILINGS = {
    "max_input_bytes": 64 * 1024**3,
    "max_records": 1_000_000,
    "max_record_bytes": 16 * 1024**2,
    "max_result_bytes": 512 * 1024**2,
}


@dataclass(frozen=True)
class Limits:
    max_input_bytes: int = 256 * 1024**2
    max_records: int = 5_000
    max_record_bytes: int = 4_096
    max_result_bytes: int = 64 * 1024**2

    def __post_init__(self) -> None:
        for item in fields(self):
            value = getattr(self, item.name)
            if type(value) is not int or not 1 <= value <= _CEILINGS[item.name]:
                raise EngineError(
                    "invalid_limit",
                    f"{item.name} must be an integer from 1 to {_CEILINGS[item.name]}",
                    ExitCode.USAGE,
                )
