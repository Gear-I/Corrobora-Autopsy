"""Read-only access to one source file, tied to its SHA-256."""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, BinaryIO

from corrobora_engine.utilities.errors import EngineError, ExitCode

_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class SourceDescription:
    """What the caller (normally Autopsy) says about the source file."""

    autopsy_content_id: int | None = None
    original_name: str | None = None
    original_path: str | None = None
    expected_sha256: str | None = None


class SourceFile:
    """A source file opened read-only.

    Hashing and parsing use the same open handle, so the bytes that were
    hashed are the bytes that get parsed.
    """

    def __init__(self, path: Path, max_bytes: int) -> None:
        self._path = path
        self._max_bytes = max_bytes
        self._stream: BinaryIO | None = None
        self._opened_state: tuple[int, int] | None = None
        self.size = 0
        self.sha256 = ""

    def __enter__(self) -> SourceFile:
        try:
            if stat.S_ISLNK(self._path.lstat().st_mode):
                raise EngineError(
                    "input_is_link", "The input is a symbolic link.", ExitCode.INPUT_ERROR
                )
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            # O_NONBLOCK keeps a named pipe from hanging the open call.
            flags |= getattr(os, "O_NONBLOCK", 0)
            descriptor = os.open(self._path, flags)
        except OSError as error:
            raise EngineError(
                "input_unreadable",
                f"The input could not be opened ({type(error).__name__}).",
                ExitCode.INPUT_ERROR,
            ) from error

        # Checked on the open descriptor: the path could have changed since lstat().
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            raise EngineError(
                "input_not_regular", "The input is not a regular file.", ExitCode.INPUT_ERROR
            )
        self._stream = os.fdopen(descriptor, "rb")
        try:
            self._hash()
        except BaseException:
            self._stream.close()
            raise
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._stream is not None:
            self._stream.close()

    def _hash(self) -> None:
        status = os.fstat(self.stream.fileno())
        if status.st_size > self._max_bytes:
            raise EngineError(
                "input_too_large",
                f"The input is {status.st_size} bytes; the limit is {self._max_bytes}.",
                ExitCode.LIMIT_EXCEEDED,
            )
        digest = hashlib.sha256()
        total = 0
        while chunk := self.stream.read(_CHUNK):
            digest.update(chunk)
            total += len(chunk)
        if total != status.st_size:
            raise EngineError(
                "input_changed", "The input changed while being read.", ExitCode.INTEGRITY_ERROR
            )
        self.size = total
        self.sha256 = digest.hexdigest()
        self._opened_state = (status.st_size, status.st_mtime_ns)
        self.stream.seek(0)

    @property
    def stream(self) -> BinaryIO:
        if self._stream is None:
            raise RuntimeError("the source file is not open")
        return self._stream

    def read_at(self, offset: int, length: int) -> bytes:
        """Read up to ``length`` bytes at a source-file-relative offset."""
        if offset < 0 or length < 0:
            raise ValueError("offset and length must not be negative")
        self.stream.seek(offset)
        return self.stream.read(length)

    def verify_expected(self, expected: str | None) -> str:
        """Compare with the caller's hash. A mismatch stops processing."""
        if expected is None:
            return "not_checked"
        if expected != self.sha256:
            raise EngineError(
                "sha256_mismatch",
                "The input does not match the SHA-256 supplied by the caller. Nothing was parsed.",
                ExitCode.INTEGRITY_ERROR,
            )
        return "match"

    def verify_unchanged(self) -> None:
        """Detect a write to the file while it was being parsed."""
        status = os.fstat(self.stream.fileno())
        if (status.st_size, status.st_mtime_ns) != self._opened_state:
            raise EngineError(
                "input_changed", "The input changed while being parsed.", ExitCode.INTEGRITY_ERROR
            )

    def to_dict(self, description: SourceDescription, hash_verification: str) -> dict[str, Any]:
        return {
            "autopsy_content_id": description.autopsy_content_id,
            "original_name": description.original_name,
            "original_path": description.original_path,
            "size_bytes": self.size,
            "sha256": self.sha256,
            "expected_sha256": description.expected_sha256,
            "hash_verification": hash_verification,
        }
