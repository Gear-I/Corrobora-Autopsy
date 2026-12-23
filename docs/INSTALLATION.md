# Installation

Pre-Alpha. **Do not install this on a workstation used for casework.** There is no published
release yet; build the package as described in `docs/DEVELOPMENT.md` in the repository.

You do not need to install Python.

## Install

1. If you were given a `SHA256SUMS.txt`, check the ZIP:

   ```powershell
   Get-FileHash .\Corrobora-Autopsy-v0.3.0-Windows-x64.zip -Algorithm SHA256
   ```

   On Linux: `sha256sum --check --ignore-missing SHA256SUMS.txt`
2. In Autopsy, choose **Tools → Python Plugins**. The plugin folder opens.
3. Extract the ZIP there, so that you have
   `python_modules/CorroboraArtifactAnalyzer/CorroboraArtifactAnalyzer.py`.
   On Linux use `unzip`, which keeps the engine executable.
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

To try it, build the two demonstration files and add the folder as **Logical Files**:

```
python tests/fixtures/demo_builder.py <folder>
```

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
