"""Engine errors and process exit codes."""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    """Process exit codes. Documented in docs/ARCHITECTURE.md."""

    OK = 0
    INTERNAL_ERROR = 1
    USAGE = 2
    PARTIAL = 3
    INPUT_ERROR = 4
    INTEGRITY_ERROR = 5
    LIMIT_EXCEEDED = 6
    INVALID_DOCUMENT = 7


class EngineError(Exception):
    """An expected failure, reported to the caller as a structured result."""

    def __init__(self, code: str, message: str, exit_code: ExitCode) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
