# Development

Python 3.11 or later. Use a virtual environment.

```
python -m pip install -e ".[dev,build]"
python -m pytest
ruff check .
```

## Optional tests

They are skipped, and listed as skipped, unless these variables are set:

| Variable | Enables |
|---|---|
| `CORROBORA_JYTHON_JAR` | Plugin logic under real Jython 2.7. Needs Java |
| `CORROBORA_AUTOPSY_HOME` | The above, plus the plugin against an installed Autopsy's classes |
| `CORROBORA_ENGINE_EXE` | Runs the command-line tests with a native engine instead of the source |

## Build and package

```
scripts\build_windows.ps1        # Windows
scripts/build_linux.sh           # Linux
```

The result is in `dist/`: the plugin folder, a ZIP and `SHA256SUMS.txt`. PyInstaller cannot
cross-compile, so build each platform on that platform. A Linux build needs a system at least as
new as the one it was built on.

`plugins/CorroboraArtifactAnalyzer` is not installable by itself. Packaging adds the engine, the
schema and the validator.

## Release

1. Run the *Release candidate* workflow. It builds the files and `SHA256SUMS.txt`, and publishes nothing.
2. Test exactly those files in Autopsy. A local build has another hash.
3. Create the release by hand, marked as a pre-release, with the text from `docs/releases/`. This needs the
   maintainer's approval. Never replace a published file: a new build gets a new version number.

## Engine commands

```
corrobora-engine --version
corrobora-engine list-parsers
corrobora-engine inspect <file>
corrobora-engine analyze --parser ntfs-mft --input <file>
corrobora-engine analyze --request <request.json>
corrobora-engine validate <result.json>
```

## Adding a parser

1. Get the artifact approved and write down where its structure is documented.
2. Subclass `ArtifactParser` and add it to `PARSERS`.
3. Give every value provenance. Report every problem as an issue.
4. Test it on a public test image, named by link and SHA-256, and compare with a tool that does not
   share code with the parser. The test-data rules are in [CLAUDE.md](../CLAUDE.md).
5. Test provenance against the source bytes, and truncation, damage and limits where an image contains
   them. Say in the pull request what could not be tested.
6. The plugin currently handles one parser and one file pattern. Extend `corrobora_bridge.py`.
