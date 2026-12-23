"""Builds synthetic demonstration files.

Written from the format description, not from the parser, and records where it
put every value, so tests can compare the parser with an independent account.
All content is invented.
"""

from __future__ import annotations

import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

HEADER_SIZE = 16
FT_2024 = 133_485_408_000_000_000  # 2024-01-01T00:00:00Z


@dataclass(frozen=True)
class Placed:
    record_id: int
    label: str
    filetime: int
    offset: int
    length: int


def record(record_id: int, label: bytes, filetime: int, state: int = 1) -> bytes:
    body = b"DREC"
    body += struct.pack("<I", 28 + len(label))
    body += struct.pack("<I", record_id)
    body += struct.pack("<H", state)
    body += struct.pack("<H", len(label))
    body += struct.pack("<Q", filetime)
    body += label
    return body + struct.pack("<I", zlib.crc32(body))


def header(count: int, version: int = 1, reserved: int = 0) -> bytes:
    return b"CRBDEMO1" + struct.pack("<HHI", version, reserved, count)


def build(items: list[tuple[int, str, int, int]]) -> tuple[bytes, list[Placed]]:
    data = header(len(items))
    placed = []
    for record_id, label, filetime, state in items:
        raw = record(record_id, label.encode("utf-16-le"), filetime, state)
        placed.append(Placed(record_id, label, filetime, len(data), len(raw)))
        data += raw
    return data, placed


SAMPLE_ITEMS = [
    (1, "SYNTHETIC alpha", FT_2024 + 1_234_567, 1),
    (2, "SYNTHETIC \u65e5\u672c\u8a9e \U0001f50d", FT_2024 + 864_000_000_000, 1),
    (3, "SYNTHETIC deleted", FT_2024 + 1, 2),
    (4, "SYNTHETIC no time", 0, 1),
]


def sample() -> bytes:
    return build(SAMPLE_ITEMS)[0]


def damaged_sample() -> bytes:
    """Record 2 has a bad CRC, and the marker of record 3 is overwritten."""
    data, placed = build(SAMPLE_ITEMS)
    changed = bytearray(data)
    changed[placed[1].offset + 24] ^= 0x01
    changed[placed[2].offset : placed[2].offset + 4] = b"XXXX"
    return bytes(changed)


def files() -> dict[str, bytes]:
    """The three files that the full check in Autopsy uses."""
    return {
        "sample.crbdemo": sample(),
        "damaged.crbdemo": damaged_sample(),
        "invalid.crbdemo": b"not a demonstration file",
    }


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sample.crbdemo").write_bytes(sample())
    (folder / "damaged.crbdemo").write_bytes(damaged_sample())
