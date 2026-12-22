"""Structured diagnostics on standard error.

Messages carry codes and counts, never evidence content, names or paths.
"""

from __future__ import annotations

import json
import logging
import sys


class _JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"level": record.levelname, "logger": record.name, "message": record.getMessage()}
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception_type"] = record.exc_info[0].__name__
            entry["location"] = _innermost_location(record.exc_info[2])
        return json.dumps(entry, sort_keys=True)


def _innermost_location(traceback) -> str | None:
    """File name and line of the failure, without the exception's own text."""
    if traceback is None:
        return None
    while traceback.tb_next is not None:
        traceback = traceback.tb_next
    code = traceback.tb_frame.f_code
    name = code.co_filename.replace("\\", "/").rsplit("/", 1)[-1]
    return f"{name}:{traceback.tb_lineno}"


def configure(verbose: bool) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_JsonLineFormatter())
    root = logging.getLogger("corrobora_engine")
    root.handlers[:] = [handler]
    root.propagate = False
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
