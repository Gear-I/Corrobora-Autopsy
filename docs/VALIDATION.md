# Validation

**Status: the `$MFT` parser has been checked on synthetic data, and against MFTECmd on one real Windows
disk, a public Windows 10 disk and nine public `$MFT` files. They differ only in damaged records. No
independent examiner has tested it. Not for casework.**

## What each level shows

| Level | Shows | Reached |
|---|---|---|
| 1. Code review, linting | Code quality | Yes, by the developer. No independent review |
| 2. Automated tests on synthetic data | The logic works on known input | Yes |
| 3. Plugin run in an installed Autopsy, synthetic data | The integration works in that setup | Yes, in command-line mode |
| 4. Manual checks in the Autopsy window | Selection, progress, cancellation, display | **Started.** See [below](#manual-checks-still-to-do) |
| 5. Run on real data by an examiner | Behaviour on real evidence | **Started.** One disk, by the developer. See [below](#one-real-windows-disk) |

CI covers levels 1 and 2. It never installs or runs Autopsy.

## Results for v0.3.0, 22 December 2026

| Check | Setup | Result |
|---|---|---|
| 193 tests: all except the six Jython and Autopsy tests | Windows 11, Python 3.12 | 190 passed, 3 skipped |
| The six Jython and Autopsy tests | Windows, classes of Autopsy 4.23.1 | Passed |
| All 199 tests | Kali Linux (WSL 2), Python 3.14 | 194 passed, 5 skipped |
| Command-line and regression tests with the native engine | Windows and Linux | 21 passed on each |
| Every `$MFT` record compared with `istat` 4.15.0 | NTFS test image, Linux | 108 base records, no difference |
| Full ingest of that image as E01 and as raw image, each twice | Autopsy 4.23.1, Windows, command line | Passed |

The runs on the real disk below were done before two later corrections: where damage in a continuation
record is reported, and the totals in the closing message of a repeated run. They have not been
repeated since. All checks in the table above include both corrections.

### One real Windows disk

The developer's own test image, about 800,000 `$MFT` records. Only counts were looked at.

| Check | Result |
|---|---|
| v0.2.0 in the Autopsy window | Finished. More than 111,000 files differ, 5,000 results listed, no damaged record reported |
| Same `$MFT` read directly from the image | Same SHA-256 and same counts as in Autopsy |
| v0.3.0 engine on that `$MFT` | 131 bursts. The ten largest hold 94 % of the files |
| v0.3.0 in the Autopsy window | Finished. 131 burst entries, 5,000 results, 2 summaries (one per NTFS partition), 1 processing issue |
| Pauses of 5, 20 and 60 minutes instead of 10 | At least 93 % of the first 4,000 files are the same. With 1 minute or 6 hours it is 69 to 76 % |
| Largest burst, about 81,000 files, listed in steps of 5,000 results | Every file reached, in 19 steps |
| Every file name compared with MFTECmd 2026.11.1 | 839,297 names and all 8 times of each: **no difference** |
| Files that differ by more than 2 seconds, worked out from MFTECmd's times | The same 111,105 files |
| Paths | 684,959 equal. The other 154,338 are unknown to both tools, because a parent folder's record was reused |

The comparison also covers name, parent, sequence number, folder and deleted state:

```
MFTECmd.exe -f <$MFT> --csv <folder> --csvf mft.csv --at
python scripts/compare_mft_with_mftecmd.py --mft <$MFT> --csv <folder>/mft.csv
```

This shows that two separately written tools read this `$MFT` the same way. It does **not** show how
Windows sets the times, why they differ, or how the parser behaves on other disks. This `$MFT` had no
damaged records.

## Results for v0.2.0, 22 December 2026

| Check | Setup | Result |
|---|---|---|
| 166 tests: all except the six Jython and Autopsy tests | Windows 11, Python 3.12 | 163 passed, 3 skipped |
| The six Jython and Autopsy tests | Windows, classes of Autopsy 4.23.1 | Passed |
| All 172 tests | Kali Linux (WSL 2), Python 3.14 | 167 passed, 5 skipped |
| Command-line and regression tests with the native engine | Windows and Linux | 21 passed on each |
| Every `$MFT` record compared with `istat` 4.15.0 | NTFS test image, Linux | 108 base records, no difference |
| Reported files compared with the log of changes | Same image | 8 of 8 files, exact to 100 ns |
| Full ingest of that image as E01 and as raw image, each twice | Autopsy 4.23.1, Windows, command line | Passed |
| 600,000 synthetic records | Windows | About one minute |

The skipped tests are explained under v0.1.0 below.

### The NTFS test image

`scripts/make_ntfs_image.py` creates files with `ntfs-3g`, logs every action, and then changes the
created time of nine files directly in the image. One change is within the tolerance and must not be
reported. The image has a deleted file, a name outside the Latin alphabet, six nested folders, and
a file with 31 names, most of them in extension records.

```
python3 scripts/compare_mft_with_istat.py --image mft-test.img --actions actions.json
python scripts/verify_in_autopsy.py --autopsy <autopsy64.exe> --work <new folder> \
    --image mft-test.img --mft-actions actions.json
```

**What this does not show:**

- `ntfs-3g` wrote the volume, not Windows. How Windows sets these times was not tested.
- The comparison uses the times of only one name per file from `istat`. For the file with 31 names,
  one of ours had to match.
- Damaged records were tested only with made-up damage, and not compared with another tool.
- The Autopsy window has not been used with this version.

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

## The Windows test disk

`scripts/make_windows_ntfs_test.ps1` shows which everyday actions make the created times differ when
Windows itself writes the disk. It creates a 128 MB virtual disk, does up to 38 logged actions on it
(create, copy, move, rename, unpack, change times, delete and others) and detaches it. 7-Zip and
Git's `unzip.exe` are used if they are installed; otherwise the log says they were skipped. It needs
Windows PowerShell as administrator, a new output folder and about two minutes:

```
powershell -ExecutionPolicy Bypass -File scripts\make_windows_ntfs_test.ps1 -OutFolder C:\ntfs-test
```

The checker needs no administrator rights and changes nothing:

```
python scripts/check_windows_ntfs_test.py C:\ntfs-test
```

It checks that the times in the `$MFT` are the ones Windows reported, that new files get a
`$FILE_NAME` time from the moment of the action, and that the parser lists exactly the files whose
times differ. Its table then shows what each action did. The table is an observation for that
Windows build, not a rule for every version.

To check the way through Autopsy too, close Autopsy and run:

```
python scripts/verify_in_autopsy.py --autopsy <autopsy64.exe> --work <new folder> --image C:\ntfs-test\test.vhd --windows-disk
```

This compares the plugin's results with the parser's own reading of the disk. The two comparisons
below check the parser itself.

### Results, 23 December 2026

Windows 11 Home, build 26300.10251. Two disks, made by the developer on one computer. The second one
adds `xcopy`, a move with Explorer, 7-Zip 26.02 and Git's `unzip.exe`.

| Check | Disk 1, 31 actions | Disk 2, 38 actions |
|---|---|---|
| The checker above | All passed | All passed |
| Differing files listed | 10 | 13 |
| Every name and time compared with MFTECmd 2026.11.1 | 124 names, 992 times, no difference | 143 names, 1,144 times, no difference |
| Every base record compared with `istat` 4.15.0 | 97, no difference | 116, no difference |
| Autopsy 4.23.1, command line, ingest run twice | All 10 files, no duplicates, disk unchanged | All 13 files, no duplicates, disk unchanged |

`istat` shows the date 1970-01-01 00:00:00 as not set. The files unpacked by `tar.exe` have it as access
time. The bytes and MFTECmd confirm the parser's value.

What the actions did to the created times. Actions done on both disks had the same effect:

| Effect | Actions |
|---|---|
| **Large difference, without deliberate change** | `robocopy` with default options; moving a file from another disk with Explorer; unpacking a ZIP with Explorer; unpacking a 7z archive that stores created times with 7-Zip |
| Less than 1 second, within the tolerance | Unpacking a ZIP with `tar.exe` |
| No difference | Create, edit, overwrite, save by replacing, delete and create again; copy with `cmd`, `Copy-Item`, `xcopy` or Explorer; move from another disk with .NET `File.Move`; move or rename an unchanged file; unpack a ZIP with `Expand-Archive`, 7-Zip or Git's `unzip.exe`; unpack a 7z archive made with default options; `expand.exe` |
| Difference, after a deliberate change of the created time | File, folder, file with hard links, deleted file |
| **No difference in spite of a deliberate change** | Renaming the file, or moving it on the same disk, *after* the change |

In the last case Windows wrote the changed time to `$FILE_NAME` too. A hard link added after the change
also got the changed time, while the first name still showed the difference.

Limits:

- One Windows 11 build. These logged actions have not been repeated on Windows 10.
- 7-Zip was run from the command line, not from its window. The archives held no created times, except
  where the table says so.
- No installer, synchronisation, backup or cloud program was used.
- The disks are new and small. They say nothing about old, large or damaged volumes.

## Nine public `$MFT` files, 23 December 2026

`$MFT` files from the [DFIR Artifact Museum](https://github.com/AndrewRathbun/DFIRArtifactMuseum), folder
`Windows/NTFSArtifacts/MFT`, commit `b26e860e`. They are not part of this repository. Every name and all its
times were compared with MFTECmd 2026.11.1 (`scripts/compare_mft_with_mftecmd.py`), with parser version 1.1.2.

| Windows | File from | Names | Files that differ | Compared with MFTECmd | SHA-256 of the `$MFT` |
|---|---|---|---|---|---|
| 10 | APTSimulatorVM | 296,313 | 95,001 | No difference | `b5be4e1d…` |
| 10 | BelkasoftCTF_InisderThreat | 198,242 | 79,978 | No difference | `cd94cf9e…` |
| 10 | RathbunVM | 146,676 | 96,645 | No difference | `3abde16a…` |
| 11 | RathbunVM | 134,412 | 90,317 | No difference | `3e1324d0…` |
| Server 2022 | APTSimulatorVM | 132,241 | 98,367 | No difference | `d8771577…` |
| Server 2012 R2 | StolenSzechuan | 111,840 | 81,738 | No difference | `a961e2f6…` |
| Not stated | tdungan | 52,185 | 13,286 | No difference | `bd96a16e…` |
| Not stated | NIST DFR-16 | 113 | 0 | No difference | `9d42474a…` |
| Not stated | xw | 606 | 30 | **14 damaged records**, see below | `2811d925…` |

The first eight hold 1,072,022 names and 8,576,176 times.

**An error was found and corrected.** In the file `xw`, four deleted files were shown in a folder that was
really a deleted *file*: the record of their folder had been used again. The parser now checks that a
parent record is a folder, and shows `(unknown)` otherwise. Version 1.1.1 and earlier have this error. The
comparison of the real disk above showed no wrong path.

**Damaged records are read differently.** The parser reports damage and does not use values it cannot
trust. MFTECmd shows them:

- Ten records have a sector without the right check value. The parser leaves them out.
- Four records have an attribute that is not valid, or that reaches past the size stated in the record. The
  parser keeps what comes before it. Two of these files are shown by their short name only, and two have no name.

Because of this, two files with different created times are not listed. All 14 records are reported as
processing issues. A record that is stored at another position than its number (nine in `xw`) is counted by its
position, with a warning. MFTECmd files it under the number.

Limits: several of these files come from virtual machines and exercises, not from computers in everyday
use. The source does not say where each one comes from. Only the `$MFT` was available, so `istat` and Autopsy
were not used.

## A complete Windows 10 disk, 23 December 2026

The *Lone Wolf* image from [Digital Corpora](https://digitalcorpora.org/corpora/scenarios/2018-lone-wolf-scenario),
an exercise made in 2018 with a real laptop: `LoneWolf.E01` to `.E09`, 512 GB, Windows 10 Education, version 1709.
It is not part of this repository. Parser version 1.1.2.

| Check | Result |
|---|---|
| The nine files after download | Size and checksum as stated by the server |
| The whole disk against the hashes in its imaging log | MD5 and SHA-1 match |
| `$MFT` of both NTFS partitions against MFTECmd 2026.11.1 | 184,415 names and 1,475,320 times. No difference |
| Two runs in Autopsy 4.23.1, command-line mode | 5,023 results after each run. No duplicates |
| Results stored by Autopsy against the engine's output for separately extracted copies of the `$MFT` files | All 5,023 results the same, 145,202 values |
| The nine files after the runs | Not changed |

89,680 files differ. The module listed 5,000, its default limit, and reported that the limit was reached.
The expected results come from the same engine, so this comparison checks the way into the case, not the
parser. The parser was checked against MFTECmd. The results were not opened in the Autopsy window.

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

[WINDOW_TEST.md](WINDOW_TEST.md) is a click-by-click list for Windows with exact expected results. It covers
steps 2 to 10 and 13 below, with a VHD in step 13. It was completed once, on the developer's computer; see
below. A run by an independent examiner is still to do.

Use a new test case and synthetic data only. Record the Autopsy version, the system, the package's
SHA-256 and the result of each step.

The run on a real image showed that the module can be installed, selected and run in the window, and
that it posts a summary. Steps 1, 11 and 12 below have not been completed as written.

| # | Do this | Expect |
|---|---|---|
| 1 | Install as in [INSTALLATION.md](INSTALLATION.md), restart, open the ingest module list | The module is listed as Pre-Alpha and synthetic |
| 2 | Add the demo files as logical files and run only this module | Progress is shown. Six records and three problems appear under Data Artifacts |
| 3 | Open a record | It is marked synthetic. Offset, length, raw bytes and SHA-256 are readable |
| 4 | Compare one value with the source file in Autopsy's hex view | The bytes at that offset match |
| 5 | Look at the ingest inbox | A summary with the same counts |
| 6 | Run the module again | No new results |
| 7 | Cancel during a run with several hundred copies of the demo file | It stops within a few seconds. `corrobora-engine` is gone from Task Manager, and `CorroboraArtifactAnalyzer` in Autopsy's temporary folder is empty |
| 8 | Run it again after cancelling | The missing results are added, without duplicates |
| 9 | Remove one file from `bin\windows-x64` and start an ingest | The module refuses to start and says the engine's files differ |
| 10 | Generate an HTML report | The records are included and still marked synthetic |
| 11 | Repeat 2 to 6 with E01 and VHDX images | Same results. Then update [COMPATIBILITY.md](COMPATIBILITY.md) |
| 12 | Repeat 1 to 8 on Linux | Same results |
| 13 | Add an NTFS image and open a *Created Time Difference* | Times, path and difference are readable. The file at that path shows the same `$STANDARD_INFORMATION` times in Autopsy |

### Window test of 24 December 2026

| | |
|---|---|
| Plugin | v0.3.0, parser 1.1.2, ZIP SHA-256 `56f15bc0f3e5204bdb6ea85ed221e316719da2a876fc45cf93cd7913f0e350fc` |
| System | Autopsy 4.23.1, Windows 11 (10.0.26300), single-user case |
| Data | Invented demo files and the test disk `test.vhd` |
| Carried out by | Automated control of the real Autopsy window on the developer's computer. **Not an independent test, and no examiner judged it** |

All steps with an exact expected result, in parts A to G, gave that result.

| Part | Result |
|---|---|
| B. Demo files | 6 records and 4 issues. A second run added none. `DREC` at offset 134 |
| C. Windows disk | 13 differences, 1 burst, 1 summary. Autopsy's *istat* output showed the same two created times for `/set-later/a.txt`. `FILE` at offset 106496 |
| D. Cancel | Stopped after 37 of 120 files, with 148 records. No engine process and no temporary files were left. The next run added 332 records and found 148, together 480 |
| E. Damaged installation | The module refused to start, with the expected message. It ran again after the file was restored |
| F. HTML report | All five result types, with 486, 13, 4, 1 and 1 rows. The times were the same as in the window |
| G. Finish | All results were there after a restart. The SHA-256 of `test.vhd` had not changed |

Done differently from the list: the engine file was renamed from a command line, the engine process was
looked up with `tasklist`, and the report was read from its files, not in a browser window. The questions
under *Your opinion* were not answered.

Problems found. The first and third were fixed after this run:

- **Result list.** The first columns are a long internal key and the same comment in every row. File name,
  path and times are off the screen.
- **HTML report.** Autopsy sorts the 31 columns by name, so path and times are far to the right.
- **Cancelled run.** Nothing tells the examiner that the results are incomplete.
- **Temporary copies.** They were written under `%TEMP%`, not in the case folder. The documentation was
  wrong about this and has been corrected ([LIMITATIONS.md](LIMITATIONS.md)).

#### After the fixes

The version number is still 0.3.0. There were two builds, told apart by the SHA-256 of their ZIP:

- **Build 1:** `e45b9015ab7533e25e063dda8974121d21aceaa05f3109e2c819eedd648a3442`
- **Build 2:** `a456989cd74e9ba604a4cf4f20b06ffdfb45a24b5782ffcf1a3821e8d6b6247b`. It only adds a correction
  for a run that is cancelled right after its last file failed. Build 1 called such a run finished.

| Check | Build and setup | Result |
|---|---|---|
| All 215 tests | Build 2. Windows 11, Python 3.12, classes of Autopsy 4.23.1 | 212 passed, 3 skipped |
| Full ingest of `test.vhd`, twice | Builds 1 and 2. Autopsy 4.23.1, Windows, command line | Passed. Path, difference and the two created times are stored first |
| Demo files: first ingest with the old build, second with the new one, same case | Build 1. Autopsy 4.23.1, Windows, command line | 10 results after each. None were added twice |
| Module cancelled at the third of three files, and right after its only file failed | Build 2. Autopsy's classes with a stand-in case | One message each, *Cancelled: results are incomplete* |
| Columns for `test.vhd` in a new case | Build 1. Autopsy window, automated control | Path, difference and SI created time are visible without scrolling |
| Run on 120 files cancelled with *Cancel current ingest module only* | Build 1. Autopsy window, automated control | 44 files done, 176 records. The inbox says *Cancelled: results are incomplete*, with these numbers |

**Not checked:** build 2 in the Autopsy window, and either build on real data. No examiner has judged the
columns yet. Results that are already in a case keep their old column order.

### Low disk space, 24 December 2026

Plugin v0.3.0, ZIP SHA-256 `f75dc4718fdf2bcc8d2e4caaf7dec6e89a63a759870605bd7dd9e05d0f716d18`. Autopsy
4.23.1 on Windows 11, command line, with eight copies of the demo file (32 records). The small drive was a
128 MB NTFS disk, made with `make_windows_ntfs_test.ps1 -EmptyDrive`. A script filled it during the run
and kept it full.

| Situation | Result | Second run, with free space |
|---|---|---|
| Temporary drive has room for the copy, but not for the largest allowed result | 8 issues, `not_enough_space` | Not done |
| Temporary drive fills up when the first file starts. `max_result_bytes` was lowered to 1 MiB so that the run starts | 8 issues, `not_enough_space` | All 32 records added. The 8 issues stay in the case |
| Drive with the case fills up after the first results. Same setting | 4 records. The other 7 files were not processed, and their failures could not be stored | 28 records added and 4 found, together 32 |

After every run no working folder was left, and the demo files had not changed. At the end, SQLite's
integrity check found no damage in the three cases.

Two earlier builds of the same day gave the same numbers. With a full case drive, the closing message was
missing from Autopsy's case log in two of three command-line runs, one of them with this build.

The full case drive was also tried with this build in the Autopsy window, under automated control:

- The inbox said *Finished with problems*: 4 records added, 7 files not processed, 7 failures that could
  not be added to the case, and the drive with the case full.
- Autopsy itself showed 15 errors. Those visible without scrolling were about database transactions and
  did not mention the full drive.
- After space was freed, a second run in the same window added 28 records and found 4, together 32.

All 216 tests ran on Windows 11 with the classes of Autopsy 4.23.1: 213 passed, 3 skipped.

**Not checked:** the `not_enough_space` issues in the Autopsy window, other file systems, network drives,
Linux, and real data.

## Before any claim about real artifacts

A parser for a real artifact needs its own validation: documented structures, controlled data with
known contents, comparison with an independent tool, and a run on real data by an examiner. See
[ARTIFACT_SELECTION.md](ARTIFACT_SELECTION.md#proposed-validation).
