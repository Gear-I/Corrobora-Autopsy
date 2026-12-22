# Validation

**Status: tested with synthetic data. Run once on a real disk image, where it had no file to read.**
The parser reads an invented format, so no result here says anything about a real forensic artifact.

## What each level shows

| Level | Shows | Reached |
|---|---|---|
| 1. Code review, linting | Code quality | Yes, by the developer. No independent review |
| 2. Automated tests on synthetic data | The logic works on known input | Yes |
| 3. Plugin run in an installed Autopsy, synthetic data | The integration works in that setup | Yes, in command-line mode |
| 4. Manual checks in the Autopsy window | Selection, progress, cancellation, display | **Started.** See [below](#manual-checks-still-to-do) |
| 5. Run on real data by an examiner | Behaviour on real evidence | **Only that it starts and finishes.** It has parsed no real data |

CI covers levels 1 and 2. It never installs or runs Autopsy.

## Results for v0.1.0, 21 and 22 December 2026

| Check | Setup | Result |
|---|---|---|
| 119 tests: all except the five Jython and Autopsy tests | Windows 11, Python 3.12 | 116 passed, 3 skipped |
| All 124 tests | Kali Linux (WSL 2), Python 3.14 | 120 passed, 4 skipped |
| Command-line and regression tests with the native engine | Windows and Linux | 20 passed on each |
| Plugin logic in Jython 2.7.4, compared with Python 3 | Windows | Passed |
| Plugin against the classes of Autopsy 4.23.1, stopping the engine on cancel, timeout and oversized output | Windows | Passed |
| Full ingest of logical files, twice | Autopsy 4.23.1, Windows, command line | Passed |
| Full ingest of a raw ext4 image, twice | Autopsy 4.23.1, Windows, command line | Passed |
| One ingest of a real E01 image | Autopsy 4.23.1, Windows, Autopsy window | Finished. No file to read, see below |
| CI workflow | GitHub Actions, Windows and Ubuntu | Passed |
| Release workflow | GitHub Actions | **Never run** |

The suite has 124 tests. On Windows the five Jython and Autopsy tests were run separately, and all
passed; they are the two rows about Jython and the Autopsy classes. Four of the five are skipped when
Jython or Autopsy is not set up, so a plain run on Windows gives 117 passed and 7 skipped.

Skipped on Windows: two tests need the right to create symbolic links, one needs POSIX named pipes.
Skipped on Linux: those four Jython and Autopsy tests.

All results are for the code of commit `cbf6465`.

The full ingest check confirms that:

- every expected record and every expected problem is in the case (6 records, 4 problems);
- every value equals the bytes at its stated offset in the source file;
- a second ingest adds nothing;
- the data source has the same SHA-256 before and after;
- no temporary evidence copies are left.

### The run on a real image

On 22 December 2026 the developer ran the packaged plugin once, in the Autopsy window, on a 2 TB
Windows disk image: an E01 in 19 segments on a network share. The image was made for testing, from a
running computer and without write blocking.

| | |
|---|---|
| Before | MD5 and SHA-1 of the whole disk equal the acquisition log and the values stored in the image |
| Plugin summary | 0 files examined, 0 records, 0 processing issues, 0 files not processed |
| After | SHA-256, size and date of all 19 segments unchanged |

This shows that the plugin loads in the Autopsy window, finishes on a disk of that size, and added
nothing false. It does not show more than that:

- The plugin found no `.crbdemo` file, so the engine had nothing to parse. Reading a file from
  an E01, or from NTFS, is still untested.
- Autopsy reported non-critical errors while adding the image. They were not examined, so its list of
  files may be incomplete.

## Repeat the full ingest check

Close Autopsy first. Allow 5 to 10 minutes. An Autopsy window opens several
times. It needs no clicks; do not close it.

```
python scripts/verify_in_autopsy.py --autopsy "C:\Program Files\Autopsy-4.23.1\bin\autopsy64.exe" --work <new folder>
```

Add `--image <file>` to use a disk image. To make one on Linux or WSL:

```
python tests/fixtures/demo_builder.py demo
printf 'not a demonstration file' > demo/invalid.crbdemo
mke2fs -t ext4 -d demo raw.dd 8M
```

It uses its own Autopsy profile and case. Autopsy's search server still writes its logs to
`%APPDATA%\autopsy\var\log\solr`.

## Manual checks still to do

Use a new test case and synthetic data only. Record the Autopsy version, the system, the package's
SHA-256 and the result of each step.

The run on a real image showed that the module can be installed, selected and run in the window, and
that it posts a summary. No step below has been completed as written.

| # | Do this | Expect |
|---|---|---|
| 1 | Install as in [INSTALLATION.md](INSTALLATION.md), restart, open the ingest module list | The module is listed as Pre-Alpha and synthetic |
| 2 | Add the demo files as logical files and run only this module | Progress is shown. Six records and three problems appear under Data Artifacts |
| 3 | Open a record | It is marked synthetic. Offset, length, raw bytes and SHA-256 are readable |
| 4 | Compare one value with the source file in Autopsy's hex view | The bytes at that offset match |
| 5 | Look at the ingest inbox | A summary with the same counts |
| 6 | Run the module again | No new results |
| 7 | Cancel during a run with several hundred copies of the demo file | It stops within a few seconds. `corrobora-engine` is gone from Task Manager, and `Temp\CorroboraArtifactAnalyzer` in the case folder is empty |
| 8 | Run it again after cancelling | The missing results are added, without duplicates |
| 9 | Remove one file from `bin\windows-x64` and start an ingest | The module refuses to start and says the engine's files differ |
| 10 | Generate an HTML report | The records are included and still marked synthetic |
| 11 | Repeat 2 to 6 with E01 and VHDX images | Same results. Then update [COMPATIBILITY.md](COMPATIBILITY.md) |
| 12 | Repeat 1 to 8 on Linux | Same results |

## Before any claim about real artifacts

A parser for a real artifact needs its own validation: documented structures, controlled data with
known contents, comparison with an independent tool, and a run on real data by an examiner. See
[ARTIFACT_SELECTION.md](ARTIFACT_SELECTION.md#proposed-validation).
