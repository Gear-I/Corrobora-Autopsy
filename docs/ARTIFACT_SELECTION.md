# Artifact selection report (for Phase 2)

Status: **`$MFT` was approved on 22 December 2026 and is implemented** ([ARTIFACT_SUPPORT.md](ARTIFACT_SUPPORT.md)).
The rest of this report is as it was when the choice was made.

Reviewed: Corrobora 0.5.0 at commit `38573d9` (source reading, not a new validation),
the installed Autopsy 4.23.1, and the community plugins listed in
[ARCHITECTURE.md](ARCHITECTURE.md#references).

## Recommendation

**NTFS `$MFT`: report `$STANDARD_INFORMATION` and `$FILE_NAME` timestamps side by side,
with the exact position of each value.** The existing Corrobora parser is a good starting
point but must be corrected first (see below).

## Comparison

| Candidate | Corrobora parser | Already in Autopsy or plugins | Byte-level provenance | Effort | Verdict |
|---|---|---|---|---|---|
| **NTFS `$MFT`** | Own parser, standard library only | Autopsy lists files from the MFT. We found no searchable artifact that compares the two timestamp sets | **Strong.** We decode every byte ourselves | Medium | **Recommended** |
| EVTX | Uses `python-evtx` | McKinnon's `Process_EVTX` and `Process_EVTX_By_EventID` | Partial. Chunk and record position are possible; values come from binary XML templates | Medium | Second choice |
| Registry | Uses `python-registry` | Recent Activity runs RegRipper; there is a hive viewer | Partial. Cell offsets, if the library exposes them reliably | Medium | Overlaps |
| Prefetch | Uses `libscca` (native library) | Recent Activity already extracts it | Weak. Windows 10 and 11 files are compressed, so offsets refer to decompressed data | Low | Duplicates Autopsy |
| ESE databases | None | Recent Activity covers SRUM and WebCache | Page-level at best | High | No parser |
| Chromium storage | None of its own (reads Hindsight output) | Recent Activity covers the main databases | Row-level for SQLite; hard for LevelDB | High | No parser |

"Overlaps" and "duplicates" are based on the modules shipped in 4.23.1, not on a
feature-by-feature test.

## Why `$MFT`

- Every value sits at a position we compute, so provenance can be checked against the source.
- It adds something: an examiner can search and sort on the difference between the two sets.
- It needs no third-party library, so nothing extra has to be packaged or licensed.
- Autopsy exposes `$MFT` as a file on NTFS volumes, so any supported image format works.
- `istat` from The Sleuth Kit gives an independent result to compare with.

## What must be fixed before the existing parser is used

These come from reading `src/corrobora/parsers/mft.py`. **They also affect the Corrobora
project itself.**

1. **The interpretation is too strong.** The code sets `likely_timestomped` and says an earlier
   `$STANDARD_INFORMATION` time is "deliberately forged". Ordinary activity causes it too:
   extracting archives, installers, and copy or sync tools that preserve timestamps. The plugin
   should report the difference as an observation and leave the conclusion to the examiner.
2. **Timestamps lose precision.** `timedelta(microseconds=raw_value / 10)` goes through a
   float. Present-day FILETIME values are too large for that, and the 100 ns digit is lost.
3. **Damage can go unreported.** A partial record at the end of the file, an attribute walk that
   stops early, and unreadable attributes are dropped or only logged at debug level.
4. **Extension records are not followed.** Files with an `$ATTRIBUTE_LIST` can have their
   `$FILE_NAME` in another record.
5. **There is no dedicated parser test file**, and we found no record of a run against a
   real `$MFT`.

## Provenance details to design for

- NTFS replaces the last two bytes of each 512-byte sector ("fixup"). A value that crosses that
  boundary does not equal the raw bytes there. Such values need `derived_data` provenance or an
  explicit note, not a plain byte-exact claim.
- Offsets are relative to the `$MFT` file. `$MFT` can be fragmented, so they are **not** disk
  offsets.

## Volume

A normal system volume has hundreds of thousands of records. One artifact per file would flood
the case. Phase 2 needs a filter, for example only records where the two sets differ by more
than a set tolerance, and must state how many records were left out.

## Proposed validation

1. Synthetic records built from the documented layout, including fixup, damage and extension
   records.
2. A small NTFS image made in a controlled way, with a log of every action and its time.
3. Comparison with `istat` for every record in that image.
4. A licensed public image, once its licence has been checked.
5. A run on real data by the examiner.

## Decision

`$MFT` was approved.
