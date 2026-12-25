# Installation

Pre-Alpha. **Do not install this on a workstation used for casework.**

You need Windows 11 x64 and Autopsy 4.23.1. Other combinations are untested. You do not need to install
Python.

## Install

1. Download the Windows ZIP and `SHA256SUMS.txt` from <https://github.com/Gear-I/Corrobora-Autopsy/releases>.
   Compare the SHA-256 of the ZIP with the one in `SHA256SUMS.txt`:

   ```powershell
   Get-FileHash .\Corrobora-Autopsy-v0.3.0-Windows-x64.zip -Algorithm SHA256
   ```

   If they differ, do not use the file.
2. In Autopsy, choose **Tools → Python Plugins**. The plugin folder opens.
3. Extract the ZIP there, so that you have
   `python_modules/CorroboraArtifactAnalyzer/CorroboraArtifactAnalyzer.py`.
   For a Linux package you built yourself, use `unzip`, which keeps the engine executable.
4. Restart Autopsy.

Use the menu to find the folder. Its location differs between releases: the installed 4.23.1 uses
`%APPDATA%\autopsy\dev\python_modules`.

## Use

1. Add a data source, or right-click one and choose **Run Ingest Modules**.
2. Select **Corrobora Artifact Analyzer** and start.
3. Results are under **Data Artifacts**:
   - *Corrobora $MFT Created Time Difference*: one entry per file name that differs. Sort by
     *Created Time Difference (s, SI minus FN)*
   - *Corrobora $MFT Burst of Differences*: groups of files created close together. Start here
   - *Corrobora $MFT Summary*: what became of every record
   - *Corrobora SYNTHETIC Demo Record (Not Evidence)*
   - *Corrobora Processing Issue*

To try it, download `Corrobora-Test-Files` from the same release, extract it, and add its folder `1-demo`
as **Logical Files**. `WINDOW_TEST.md` in it lists what to expect.

## Update or remove

Close Autopsy, delete the `CorroboraArtifactAnalyzer` folder in `python_modules`, and extract the
new version if you are updating. Results already in a case stay there.

## Problems

| Message | What to do |
|---|---|
| The processing engine for ... is not installed | You have the source folder or the package for another system. Install the right package |
| The engine's files differ from its manifest | The extraction was incomplete, or security software removed a file. Extract the ZIP again |
| The engine file is not marked executable | Linux: `chmod +x bin/linux-x64/corrobora-engine` |
| The module is not listed | `python_modules` needs the whole `CorroboraArtifactAnalyzer` folder, not only the `.py` file. Check step 3, restart Autopsy, and look in **Help → Open Log Folder** |

The engine is not code-signed, so Windows or security software may warn about it.
