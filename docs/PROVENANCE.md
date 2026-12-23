# Provenance

Every value says where it came from, or why that is not known.

## Availability

| Value | Meaning |
|---|---|
| `byte_exact` | Offset, length and reference are known, and the raw bytes are included |
| `record_level` | The record is known, the bytes are not. `limitation` says why |
| `source_only` | Only the source file is known. `limitation` says why |

An offset is never estimated. If a library does not expose it, it stays `null`.

## What an offset is relative to

| `offset_reference` | Measured from |
|---|---|
| `source_file` | Start of the file's content as Autopsy presents it |
| `database_page` | Start of the page in `database_page` |
| `logical_record` | Start of the record |
| `derived_data` | Decompressed or reconstructed data. Not a position in the evidence file |
| `physical_disk` | Start of the disk or image. Reserved; no parser produces it |

A `source_file` offset is **not** a disk offset. Files can be fragmented, sparse or compressed.

## How each field is derived

| Field | Origin |
|---|---|
| Autopsy content id, file name, path | `getId()`, `getName()`, `getUniquePath()` |
| Source SHA-256 | Computed from the bytes read through Autopsy, then again by the engine on the copy it parses. Both must match, and must match Autopsy's own SHA-256 if the case has one |
| Record identifier | Read from the record |
| Byte offset and length | Computed from the format's layout and the length field |
| Raw value | Hex of exactly those bytes |
| Parsed value | Decoded from the raw value; `null` if it cannot be decoded without guessing |
| Original timestamp | The stored integer, unchanged |
| Normalized timestamp | Integer arithmetic at 100 ns precision, in UTC |
| Recovery status | `active`, `recovered`, `damaged` or `not_determined` |
| Source file allocation | The Sleuth Kit's allocated/unallocated flag |
| Table, column, registry path, page | Always `null` so far. Reserved for later parsers |

## `$MFT` values

- Offsets are relative to the `$MFT` file, which can be fragmented on disk.
- NTFS replaces the last two bytes of every 512-byte sector with a check value and keeps the real
  bytes at the start of the record. A value that includes such bytes is marked `derived_data`: its
  raw bytes are the restored ones, and its offset is inside the restored record.
- The path is put together from several records, so it is `record_level`.
- The difference is calculated from the two created times, so it is `record_level` too.
- Bursts are calculated from many records. Each entry states the pause that was used.

## Checking a value by hand

1. In Autopsy, open the source file of the artifact in the **Hex** viewer.
2. Go to the artifact's *Byte Offset*.
3. Compare *Byte Length* bytes with `raw_hex` in *Field Values and Provenance (JSON)*.
