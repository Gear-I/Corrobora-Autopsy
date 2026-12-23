"""Result models shared by every parser.

The JSON form of these models is defined by ``schemas/result.schema.json``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class OffsetReference(StrEnum):
    """What a byte offset is measured from. Never mix these up."""

    SOURCE_FILE = "source_file"
    DATABASE_PAGE = "database_page"
    LOGICAL_RECORD = "logical_record"
    PHYSICAL_DISK = "physical_disk"
    DERIVED_DATA = "derived_data"


class Availability(StrEnum):
    """How precisely a value can be traced back to its source."""

    BYTE_EXACT = "byte_exact"
    RECORD_LEVEL = "record_level"
    SOURCE_ONLY = "source_only"


class RecoveryStatus(StrEnum):
    """Condition of the record as found in the source."""

    ACTIVE = "active"
    RECOVERED = "recovered"
    DAMAGED = "damaged"
    NOT_DETERMINED = "not_determined"


class Severity(StrEnum):
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class Provenance:
    """Where a value came from. Unknown positions stay ``None``, with a reason."""

    availability: Availability
    derivation: str
    offset_reference: OffsetReference | None = None
    byte_offset: int | None = None
    byte_length: int | None = None
    record_identifier: str | None = None
    table_name: str | None = None
    column_name: str | None = None
    registry_path: str | None = None
    database_page: int | None = None
    limitation: str | None = None

    def __post_init__(self) -> None:
        position = (self.offset_reference, self.byte_offset, self.byte_length)
        if self.availability is Availability.BYTE_EXACT:
            if None in position:
                raise ValueError("byte_exact provenance needs offset, length and reference")
        else:
            if position != (None, None, None):
                raise ValueError("only byte_exact provenance may carry a byte position")
            if not self.limitation:
                raise ValueError("provenance without a byte position must explain why")

    def to_dict(self) -> dict[str, Any]:
        return {
            "availability": self.availability.value,
            "derivation": self.derivation,
            "offset_reference": self.offset_reference.value if self.offset_reference else None,
            "byte_offset": self.byte_offset,
            "byte_length": self.byte_length,
            "record_identifier": self.record_identifier,
            "table_name": self.table_name,
            "column_name": self.column_name,
            "registry_path": self.registry_path,
            "database_page": self.database_page,
            "limitation": self.limitation,
        }


@dataclass(frozen=True)
class Timestamp:
    """A timestamp as stored, and its UTC form when one can be derived."""

    original_value: str
    original_encoding: str
    normalized_utc: str | None
    precision: str
    interpretation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_value": self.original_value,
            "original_encoding": self.original_encoding,
            "normalized_utc": self.normalized_utc,
            "precision": self.precision,
            "interpretation": self.interpretation,
        }


@dataclass(frozen=True)
class Field:
    """One parsed value with the raw bytes it was decoded from."""

    name: str
    value_type: str
    raw_hex: str | None
    parsed_value: str | int | None
    provenance: Provenance
    timestamp: Timestamp | None = None
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value_type": self.value_type,
            "raw_hex": self.raw_hex,
            "parsed_value": self.parsed_value,
            "timestamp": self.timestamp.to_dict() if self.timestamp else None,
            "provenance": self.provenance.to_dict(),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class Record:
    """One artifact record."""

    record_index: int
    record_identifier: str
    recovery_status: RecoveryStatus
    provenance: Provenance
    fields: tuple[Field, ...]
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_index": self.record_index,
            "record_identifier": self.record_identifier,
            "recovery_status": self.recovery_status.value,
            "provenance": self.provenance.to_dict(),
            "fields": [item.to_dict() for item in self.fields],
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class Issue:
    """A problem the examiner must be told about."""

    severity: Severity
    code: str
    message: str
    record_index: int | None = None
    byte_offset: int | None = None
    byte_length: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "record_index": self.record_index,
            "byte_offset": self.byte_offset,
            "byte_length": self.byte_length,
        }


@dataclass(frozen=True)
class Burst:
    """Files whose times follow each other closely. Calculated, not stored in the evidence."""

    first: Timestamp
    last: Timestamp
    files: int
    listed: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "first": self.first.to_dict(),
            "last": self.last.to_dict(),
            "files": self.files,
            "listed": self.listed,
        }


@dataclass(frozen=True)
class Bursts:
    """All bursts. ``entries`` can be capped; the two totals then say what is missing."""

    entries: tuple[Burst, ...]
    bursts_omitted: int = 0
    files_omitted: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "entries": [item.to_dict() for item in self.entries],
            "bursts_omitted": self.bursts_omitted,
            "files_omitted": self.files_omitted,
        }


@dataclass
class ParseOutcome:
    """Everything a parser returns: records, problems and accounting."""

    records: list[Record] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    records_declared: int | None = None
    bytes_not_parsed: int = 0
    # For parsers that select records: how many were looked at, and what became of them.
    records_examined: int | None = None
    records_by_result: list[tuple[str, int]] | None = None
    bursts: Bursts | None = None
