# Known limitations (v0.3.0, Pre-Alpha)

**Not for casework.** Only the developer has checked the `$MFT` parser: on synthetic data, two small test
disks, one real disk, nine public `$MFT` files and one public Windows 10 disk.

## Scope

- Two parsers: NTFS `$MFT`, and an invented format (`*.crbdemo`) whose records are synthetic and
  labelled so.
- Files are found by name, then checked by content. A renamed file is not found. The name `$MFT` has
  to match exactly.
- Files that Autopsy extracts from archives, or carves, during the same ingest may be missed.
  Run the module again afterwards.
- Demo files: parsing stops at the first record whose boundaries cannot be trusted. The rest is
  reported as not parsed. Nothing is carved.

## `$MFT`

- **A difference is not a sign of manipulation.** Moving files from another disk with Explorer,
  extracting archives, installers, and copy or
  synchronisation tools cause it too. No difference does not show that a time is genuine.
- **A renamed or moved file can hide a changed time.** On the Windows 11 test disk, renaming a file or
  moving it on the same disk after its created time was changed removed the difference. The plugin
  does not list such a file ([VALIDATION.md](VALIDATION.md#the-windows-test-disk)).
- Only the *created* times are compared, with a tolerance of 2 seconds. The other times are shown.
  Windows rarely updates them in `$FILE_NAME`, so a difference there is normal.
- At most `max_records` results are listed, those from the smallest bursts first. A Windows system
  disk can have 20 times more. The number left out is always stated, and a
  time range lists the rest in several runs.
- **The order is for reading, not a measure of suspicion.** A changed file can be part of a large
  burst.
- Bursts depend on the `$FILE_NAME` times, which can be changed or carried over, and on
  `mft_burst_gap_seconds`, which is a choice. Other pauses were compared on one real disk only.
- At most 5,000 burst entries are added. If there are more, the smallest are left out and counted.
- Changing the pause and running again adds a second set of results next to the first.
- For a deleted file, the path uses the folders as they are now. An unknown parent is shown as
  `(unknown)`.
- A damaged record is reported and left out, or read up to the damage. A file with different times can be
  missing because of it. Other tools may show such records. If the first record is damaged, the whole file is refused.
- `$MFTMirr`, `$LogFile`, `$UsnJrnl` and shadow copies are not used.
- The results are attached to the `$MFT` file, not to the file they describe.
- A temporary copy of the `$MFT` needs free space, often 1 GB or more, on the drive with Autopsy's
  temporary folder. That can be a different drive from the case. Room for the largest allowed result
  (`max_result_bytes`, 128 MiB by default) is needed too, or the file is reported as `not_enough_space`.

## In Autopsy

- Results already posted stay in the case when an ingest is cancelled. Running the module again
  completes them without duplicates.
- Duplicate detection compares with the artifacts already in the case. Two ingest jobs running on
  the same file at the same moment could both add a record.
- If the drive with the case fills up, failures cannot be stored in the case, and Autopsy's case log can
  be cut off. Only the message in the inbox then says so. Free some space and run the module again.
- A processing issue stays in the case after a later run has processed the file.
- NUL characters in text are shown as `\0`. The raw bytes are unchanged.
- Autopsy's result list shows an emoji as code, for example `\ud83d\udd0d`. The text stored in the case is
  correct.
- The times are text attributes, so they do not appear in the timeline.
- Temporary copies of evidence files exist while the engine runs. They are deleted, not wiped. If
  Autopsy is killed, `CorroboraArtifactAnalyzer` in Autopsy's temporary folder can still hold one.
- **That folder can be outside the case.** Autopsy decides where it is: **Tools → Options → Application**,
  *Root Temp Directory*. With *Local temp directory* on Windows it is under `%TEMP%\Autopsy`, normally on
  the system drive. To keep the copies with the case, choose *Temp folder in case directory* before you
  open the case.
- A cancelled run posts *Cancelled: results are incomplete* to the inbox and to the case log. No result in
  the case says so.
- Autopsy sorts the columns of its HTML report by name. The plugin cannot put the useful ones first there.
- Cancelling does not interrupt the check of a finished result. With thousands of results that takes a
  minute or more.
- Autopsy must be restarted after a plugin update.

## Default limits

Set in `config/plugin.json`. Reaching a limit is always reported.

| Setting | Default |
|---|---|
| `engine_timeout_seconds` | 1,800 per file |
| `max_files_per_data_source` | 1,000 |
| `max_input_bytes` | 4 GiB |
| `max_records` | 5,000 per file |
| `max_record_bytes` | 4,096 |
| `max_result_bytes` | 128 MiB |
| `mft_burst_gap_seconds` | 600 |
| `mft_created_from`, `mft_created_to` | `null`: no time range |

## Validation

See [VALIDATION.md](VALIDATION.md) for what has and has not been tested.
