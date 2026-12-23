"""Builds synthetic ``$MFT`` files with invented names and times.

Written from the documented NTFS layout and kept apart from the parser, so an
error in one does not hide in the other.
"""

from __future__ import annotations

import struct

SIZE = 1024
IN_USE, FOLDER = 1, 2
WIN32, DOS, BOTH = 1, 2, 3
DAY = 86_400 * 10_000_000
T0 = 133_801_632_001_234_567  # an invented present-day time with a 100 ns digit
SAME = (T0, T0 + 1, T0 + 2, T0 + 3)


def reference(number: int, sequence: int) -> int:
    return number | sequence << 48


def _resident(kind: int, content: bytes) -> bytes:
    length = (24 + len(content) + 7) // 8 * 8
    header = struct.pack("<IIBBHHHIHBB", kind, length, 0, 0, 24, 0, 0, len(content), 24, 0, 0)
    return (header + content).ljust(length, b"\0")


def standard(times=SAME) -> bytes:
    return _resident(0x10, struct.pack("<4Q", *times) + bytes(16))


def file_name(name: str | bytes, parent: int, times=SAME, namespace: int = WIN32) -> bytes:
    raw = name if isinstance(name, bytes) else name.encode("utf-16-le")
    fixed = struct.pack("<Q4QQQII", parent, *times, 0, 0, 0, 0)
    return _resident(0x30, fixed + bytes([len(raw) // 2, namespace]) + raw)


def filler(length: int) -> bytes:
    """An attribute the parser has to step over ($DATA)."""
    return _resident(0x80, b"x" * length)


def attribute_list() -> bytes:
    return _resident(0x20, bytes(32))


def record(
    number: int,
    *attributes: bytes,
    sequence: int = 1,
    flags: int = IN_USE,
    base: int = 0,
    size: int = SIZE,
) -> bytes:
    sectors = size // 512
    first = (48 + 2 * (sectors + 1) + 7) // 8 * 8
    body = b"".join(attributes) + struct.pack("<II", 0xFFFFFFFF, 0)
    data = bytearray(size)
    struct.pack_into("<4sHHQ", data, 0, b"FILE", 48, sectors + 1, 0)
    struct.pack_into("<HHHHII", data, 16, sequence, 1, first, flags, first + len(body), size)
    struct.pack_into("<QHHI", data, 32, base, 9, 0, number)
    assert first + len(body) <= size
    data[first : first + len(body)] = body
    check = b"\x07\x00"
    data[48:50] = check
    for sector in range(sectors):
        end = (sector + 1) * 512
        data[50 + 2 * sector : 52 + 2 * sector] = data[end - 2 : end]
        data[end - 2 : end] = check
    return bytes(data)


def table(records: dict[int, bytes], size: int = SIZE) -> bytes:
    """Place records by number. Slots without a record are empty."""
    root = reference(5, 5)
    records = {
        0: record(0, standard(), file_name("$MFT", root, namespace=BOTH), size=size),
        5: record(
            5, standard(), file_name(".", root), sequence=5, flags=IN_USE | FOLDER, size=size
        ),
        **records,
    }
    return b"".join(records.get(n, bytes(size)) for n in range(max(records) + 1))
