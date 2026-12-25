# Test in the Autopsy window

About 45 minutes for a first run. It uses invented data only. Work through the parts in order and fill in the last column:
**OK**, **Not OK** or **Skipped**. For anything other than OK, add what you saw and take a screenshot.

Expected results come from runs of v0.3.0 (parser 1.1.2), from the plugin's code, and
from the source code of Autopsy 4.23.1. If a button or menu has another name, write that down too.

| | |
|---|---|
| Tester and date | |
| Autopsy version (**Help → About**) | |
| Windows version | |
| SHA-256 of the plugin ZIP | |

## What you need

`Corrobora-Test-Files-v0.3.0.zip` from the release has the first two folders, this list and the script for the
disk. Extract it first. The script needs administrator rights; without them, skip part C.

| Name | Contents | Path on the developer's computer |
|---|---|---|
| Demo folder | `sample.crbdemo`, `damaged.crbdemo` and `invalid.crbdemo` | `C:\corrobora-stage3\1-demo` |
| Cancel folder | 120 copies of `sample.crbdemo` | `C:\corrobora-stage3\2-cancel` |
| Windows disk | `test.vhd`, made by `scripts/make_windows_ntfs_test.ps1` | `C:\ntfs-test3\test.vhd` |

Do not double-click `test.vhd` in Windows: that mounts it and can change it. Its SHA-256 must be the same
before and after the test:

```powershell
Get-FileHash C:\ntfs-test\test.vhd -Algorithm SHA256
```

That is the path if you made the disk as described [below](#make-the-test-files). Its first hash is also in
`actions.json`, next to the disk. Expected for the developer's disk: `3625d66f127e5e6dceb964182ee4161fbfc2fa3dc99a6bfe6f5171f057e9e16f`.
Another disk made with the script has other hashes, times and offsets. The number of results in part C can
differ too, if 7-Zip or Git is not installed. Compare the times with *istat* as in C7, and write down what you
get.

**Each time you add a data source:** click **Add Data Source**, keep **Generate new host name based on data
source name**, and choose the type and file given. At **Configure Ingest**, click **Deselect All** and tick only
**Corrobora Artifact Analyzer**.

After you create a case, Autopsy may open this window by itself.

Check the path before you click **Next**. Autopsy may fill in the folder of the last disk image you opened,
which can be real evidence.

**The inbox** is the *Ingest Messages* button in the toolbar. Click a message to read its details. The
arrow at the top left goes back to the list. The newest message is at the bottom.

**Hex tab:** if **Jump to Offset** is not visible, drag the border above the tabs up or down a little.

## Part A. Start

| # | Do this | Expect | Result |
|---|---|---|---|
| A1 | Start Autopsy. Create a **new** single-user case, for example in `C:\corrobora-stage3\case` | The case opens | |
| A2 | Add the Demo folder: type **Logical Files**, **Local files and folders**, **Add** | At *Configure Ingest*, **Corrobora Artifact Analyzer** is in the list. Its description says *Pre-Alpha, not for casework* | |
| A3 | Tick only this module and finish | The run ends without an error window | |

## Part B. Demo files

| # | Do this | Expect | Result |
|---|---|---|---|
| B1 | Open the inbox message | *Finished with problems*. Files examined: 3. Records added: 6. Processing issues added: 4. Files not processed: 1. The other counts are 0 | |
| B2 | Open **Data Artifacts → Corrobora SYNTHETIC Demo Record (Not Evidence)** | 6 results, 4 from `sample.crbdemo` and 2 from `damaged.crbdemo` | |
| B3 | Open **Data Artifacts → Corrobora Processing Issue** | 4 results, 3 for `damaged.crbdemo` and 1 for `invalid.crbdemo` | |
| B4 | Select *SYNTHETIC deleted* from `sample.crbdemo` and open the **Data Artifacts** tab below | *Byte Offset* 134, *Byte Length* 62, *Normalized Timestamp (UTC)* `2024-01-01T00:00:00.0000001Z`. The text is readable and says that the data is synthetic | |
| B5 | Open the **Hex** tab for the same result. Enter `134` at **Jump to Offset** | The bytes at offset 134 (hex 86) start with `44 52 45 43`, shown as `DREC` | |
| B6 | Right-click the Demo data source, choose **Run Ingest Modules**, and run only this module again | Inbox: Records added: 0. Records already in the case: 6. Processing issues added: 0. Processing issues already in the case: 4. Still 6 and 4 results | |

## Part C. Windows disk

| # | Do this | Expect | Result |
|---|---|---|---|
| C1 | Add `test.vhd`: type **Disk Image or VM File**. Note the time zone you choose. Run only this module | Inbox: *Finished*. Files examined: 1. Records added: 13. All other counts are 0 | |
| C2 | Open **Corrobora $MFT Summary** | 1 result. You can tell how many records were examined and what became of them | |
| C3 | Open **Corrobora $MFT Burst of Differences** | 1 result with 13 files | |
| C4 | Open **Corrobora $MFT Created Time Difference** and sort by *Created Time Difference (s, SI minus FN)* | 13 results. Path, difference and the two created times are the first columns after the source and Autopsy's *S*, *C* and *O*. The largest value is 2592000, for `/set-later/a.txt` | |
| C5 | Select that result and open the **Data Artifacts** tab | *SI Created* `2027-01-22T14:44:00.1907303Z`, *FN Created* `2026-12-23T14:44:00.1907303Z`, *later by 30 days*. *Byte Offset* 106496 | |
| C6 | Open the **Hex** tab. Enter `106496` at **Jump to Offset** | The bytes at that offset (hex 1a000) start with `46 49 4c 45`, shown as `FILE` | |
| C7 | In the tree, open the disk, then `set-later`, and select `a.txt`. Open the **File Metadata** tab and scroll to the *istat* output | *Created* under `$STANDARD_INFORMATION` and under `$FILE_NAME` are the two times from C5. The hour can differ because of the time zone. Minutes, seconds and decimals must be the same. *istat* adds two zeros at the end | |
| C8 | Find `/set-then-delete/a.txt` in the list from C4 | *Recovery Status* is `recovered` | |
| C9 | Read the comment of any result without help from the guide | It is clear that a difference is not proof of manipulation | |

## Part D. Cancel and continue

| # | Do this | Expect | Result |
|---|---|---|---|
| D1 | Add the Cancel folder as in A2 and start | A progress bar with a percentage appears at the bottom right. The whole run takes about a minute | |
| D2 | After a few seconds, click the button to the right of the progress bar and then **Yes**. In the next window choose **Cancel all ingest modules** and **Yes** | It stops within a few seconds | |
| D3 | Open Task Manager, **Details** | No `corrobora-engine.exe` | |
| D4 | Leave the case open. Find Autopsy's temporary folder: **Tools → Options → Application**, *Root Temp Directory*. For *Local temp directory* it is `%TEMP%\Autopsy\<case name and date>\Temp`. Open `CorroboraArtifactAnalyzer` in it | Empty | |
| D5 | Look at the demo records whose source is a `copy-….crbdemo` file, and at the inbox | Fewer than 480 records. The inbox says *Cancelled: results are incomplete*, after how many of 120 files, and to run the module again | |
| D6 | Run the module again on the Cancel folder and let it finish | Files examined: 120. *Records added* and *Records already in the case* add up to 480. No processing issues | |

## Part E. Damaged installation

| # | Do this | Expect | Result |
|---|---|---|---|
| E1 | Choose **Tools → Python Plugins**. Open `CorroboraArtifactAnalyzer\bin\windows-x64\_internal` and rename `select.pyd` to `select.pyd.off` | | |
| E2 | Run the module again on the Demo folder | A window *Ingest Module Startup Failure* says: *The engine's files differ from its manifest. Reinstall it.* No results are added | |
| E3 | **Rename the file back to `select.pyd`** and run the module again | It runs. The counts are the same as in B6 | |

## Part F. Report

| # | Do this | Expect | Result |
|---|---|---|---|
| F1 | Click **Generate Report**, choose **HTML Report**, all data sources, **All Results** | The progress bar says *Complete* | |
| F2 | Open the report | The five Corrobora result types from this test are listed | |
| F3 | Find the demo records | Still marked as synthetic, not evidence | |
| F4 | Find `/set-later/a.txt` | The same times as in C5. **Note whether the table can be read**, or whether columns are cut off or too wide | |

## Part G. Finish

| # | Do this | Expect | Result |
|---|---|---|---|
| G1 | Close Autopsy, open it again and open the case | All results are still there | |
| G2 | Close Autopsy. Calculate the SHA-256 of `test.vhd` again | The same as at the start | |

## Your opinion

1. Which step was unclear?
2. Which column or word did you not understand?
3. What would you want to know from a result that it does not say?

## Make the test files

**Demo and Cancel folder:** in the ZIP with the test files. From the repository folder, with Python 3.11 or
later, `python scripts/make_test_kit.py` makes that ZIP in `dist/`.

**Windows disk:** open PowerShell as administrator, go to the folder with the script, and run

```powershell
powershell -ExecutionPolicy Bypass -File .\make_windows_ntfs_test.ps1 -OutFolder C:\ntfs-test
```

It creates and formats a new 128 MB virtual disk in that folder and changes no other disk. The result is
`C:\ntfs-test\test.vhd`. `actions.json` next to it lists what was done, with the SHA-256 of the disk.
