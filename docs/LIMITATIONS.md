# Known limitations (v0.1.0, Pre-Alpha)

**Not for casework.** This version parses no real forensic artifact.

## Scope

- The only parser reads an invented format (`*.crbdemo`). Its records are synthetic and labelled so.
- Files are found by name, then checked by content. A renamed file is not found.
- Files that Autopsy extracts from archives, or carves, during the same ingest may be missed.
  Run the module again afterwards.
- Parsing stops at the first record whose boundaries cannot be trusted. The rest is reported as
  not parsed. Nothing is carved.

## In Autopsy

- Results already posted stay in the case when an ingest is cancelled. Running the module again
  completes them without duplicates.
- Duplicate detection compares with the artifacts already in the case. Two ingest jobs running on
  the same file at the same moment could both add a record.
- NUL characters in text are shown as `\0`. The raw bytes are unchanged.
- The times are text attributes, so they do not appear in the timeline.
- Temporary copies of evidence files exist while the engine runs. They are deleted, not wiped. If
  Autopsy is killed, `Temp/CorroboraArtifactAnalyzer` in the case folder can still hold one.
- Autopsy must be restarted after a plugin update.

## Default limits

Set in `config/plugin.json`. Reaching a limit is always reported.

| Setting | Default |
|---|---|
| `engine_timeout_seconds` | 300 per file |
| `max_files_per_data_source` | 1,000 |
| `max_input_bytes` | 256 MiB |
| `max_records` | 5,000 per file |
| `max_record_bytes` | 4,096 |
| `max_result_bytes` | 64 MiB |

## Validation

See [VALIDATION.md](VALIDATION.md) for what has and has not been tested.
