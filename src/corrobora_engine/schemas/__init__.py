"""The versioned JSON contract between the plugin and the engine."""

from __future__ import annotations

from functools import cache
from importlib import resources
from typing import Any

from corrobora_engine.schemas import corrobora_schema_validator as validator

SCHEMA_VERSION = "1.0.0"
RESULT_SCHEMA_NAME = "corrobora-autopsy/result"
REQUEST_SCHEMA_NAME = "corrobora-autopsy/request"


@cache
def load_schema(kind: str) -> dict[str, Any]:
    if kind not in ("request", "result"):
        raise ValueError("unknown schema")
    text = resources.files(__name__).joinpath(f"{kind}.schema.json").read_text("utf-8")
    return validator.load_json_strict(text)


__all__ = [
    "REQUEST_SCHEMA_NAME",
    "RESULT_SCHEMA_NAME",
    "SCHEMA_VERSION",
    "load_schema",
    "validator",
]
