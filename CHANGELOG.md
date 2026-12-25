# Changelog

## 0.3.0

First public pre-release, for testing only.

A real Windows disk had more than 100,000 differences, far more than can be listed.

- Differing files are grouped into bursts, with one entry per burst, so that all are accounted for.
- Files from the smallest bursts are listed first, instead of the lowest record numbers.
- A time range can be set, to list any burst completely.
- New settings: `mft_burst_gap_seconds`, `mft_created_from`, `mft_created_to`.
- JSON contract 1.2.0: `options` and `bursts`.
- Script that compares the parser with MFTECmd, name by name.
- Path, difference and created times are the first columns of the result list. The internal key is last.
- A cancelled run says in the inbox that its results are incomplete.
- A full drive is reported as such, and a file is only started if its largest allowed result fits too.
- The Windows package no longer has copies of Windows' own runtime files, and has the licence texts of the
  software included in Python.
- Test files for examiners, as a separate download.

## 0.2.0 (not published)

First real artifact: NTFS `$MFT`.

- Lists files whose created time differs by more than 2 seconds between `$STANDARD_INFORMATION`
  and `$FILE_NAME`, with all eight times, the path, and the position of every value.
- A summary in the case says what became of every `$MFT` record, so nothing is left out silently.
- JSON contract 1.1.0: `records_examined` and `records_by_result` in the statistics.
- Higher default limits: 4 GiB input, 128 MiB output, 30 minutes per file.
- Scripts that make a small NTFS image with known activity and compare the parser with `istat`.

## 0.1.0 (not published)

Proof of concept. Parses synthetic demonstration files only.

- Python 3 engine with `analyze`, `inspect`, `list-parsers` and `validate`.
- Versioned JSON contract with a validator shared by the engine and the plugin.
- Autopsy data source ingest module with provenance, duplicate detection, cancellation, timeouts
  and processing issues stored in the case.
- Native builds, packaging and CI for Windows x64 and Linux x64.
- Artifact selection report for the next phase.
