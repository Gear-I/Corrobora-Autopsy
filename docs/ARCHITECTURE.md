# Architecture

## Overview

```
Autopsy
  └─ CorroboraArtifactAnalyzer.py   Jython 2.7: Autopsy APIs only
       ├─ corrobora_bridge.py       checks, request, result mapping, cleanup
       └─ corrobora_schema_validator.py   the JSON contract
            │  request.json ──►  corrobora-engine (native, Python 3)
            ◄── result.json       parsing and provenance
```

For each matching file, the plugin:

1. creates a private folder in the temporary folder that Autopsy sets for the case, which can be outside
   the case folder ([LIMITATIONS.md](LIMITATIONS.md));
2. copies the content there through Autopsy, hashing the bytes as they are read;
3. runs the engine with an argument list (no shell);
4. validates the result and checks that it belongs to this request and this file;
5. deletes the temporary files;
6. adds artifacts that are not in the case yet, and posts them to the Blackboard.

## Decisions

| Decision | Reason |
|---|---|
| **Data source ingest module**, not a file ingest module | It gets a progress bar and can be cancelled by itself. The target artifacts are few, known files. Drawback: files that Autopsy extracts from archives or carves during the same ingest may be missed ([LIMITATIONS.md](LIMITATIONS.md)) |
| **One engine process per file** | A crash, timeout or limit affects one file only |
| **PyInstaller one-folder build** | A one-file build unpacks into the user's temporary folder on every run and leaves it there when stopped |
| **No run-time dependencies in the engine** | Less to license, audit and package |
| **One validator file for both sides** | The plugin and the engine cannot drift apart. Tests compare it with the `jsonschema` package |
| **Evidence names go into `request.json`** | Never on a command line or in a file name |
| **Problems become artifacts too** | Log lines and pop-up messages get lost. "Corrobora Processing Issue" stays in the case |
| **No `TSK_DATETIME`** | It has only whole-second precision, and Autopsy already puts the `$STANDARD_INFORMATION` times into the timeline |

## JSON contract, version 1.2.0

Schemas: [request](../src/corrobora_engine/schemas/request.schema.json),
[result](../src/corrobora_engine/schemas/result.schema.json).

- Any change to the schema changes its version. The plugin accepts exactly one version.
- Output is ASCII JSON with sorted keys and no run time or machine name, so the same input gives
  the same bytes. `request_id` is the one value that changes per run in Autopsy.
- Duplicate keys, `NaN`, deep nesting, oversized documents and unknown properties are rejected.
- A parser that selects records states how many it examined and what became of each
  (`records_by_result`). The counts have to add up.
- `bursts` groups the selected records by time, and also has to account for all of them. `options`
  repeats the settings that decided what is listed.
- `result_rule_errors()` checks what a schema cannot: byte ranges inside the file, raw bytes that
  match their length, a status that matches the issues, and so on.

### Status and exit codes

| Code | Meaning | Records imported |
|---|---|---|
| 0 | Complete, no issues | Yes |
| 1 | Internal error | No |
| 2 | Wrong usage | No |
| 3 | Partial: records and issues | Yes, both |
| 4 | Input missing, unreadable or unsupported | No |
| 5 | Hash mismatch, or the input changed | No |
| 6 | A limit was exceeded | No |
| 7 | Invalid JSON document | No |

`analyze` always writes a result document, except for command-line usage errors.

## Process control

Autopsy's `ExecUtil` checks once a second for cancellation, timeout and oversized output. If
`ExecUtil` itself fails to stop the engine, the plugin stops it directly.

## Duplicates

Each artifact has a `CORROBORA_RECORD_KEY`: a SHA-256 over all its values, including the source
hash and the parser version. A record whose key is already on that file is skipped. A new parser
or engine version gives new keys, so its results are added next to the old ones.

The key is made before the values are put in the order for display. Changing that display order does not
change any key.

## Autopsy loader behaviour to remember

From `JythonModuleLoader.java` in 4.23.1:

- Autopsy searches each `.py` file line by line for `class ` and `IngestModuleFactory`. Only the
  factory may match.
- The plugin folder is on `sys.path` only while loading, so helpers are imported at the top.
- The main file is reloaded, helper modules are not. **Restart Autopsy after an update.**
- All plugins share one `sys.modules`, so helper names must be unique.

## Threat model

Evidence and engine output are untrusted. The engine manifest detects a damaged or incomplete
installation; it does not protect against someone who can write to the plugin folder.

## References

APIs were checked in this source code and against the installed 4.23.1 jars:

| Project | Version | Commit |
|---|---|---|
| [Autopsy](https://github.com/sleuthkit/autopsy) | 4.23.1 | `bbf4002ecb41bce02021b180e613dd0b2f864d20` |
| [The Sleuth Kit](https://github.com/sleuthkit/sleuthkit) | 4.15.0 | `01de0345edaa1ebf21dba6939a7c6bc7129e6e7d` |
| [Autopsy-Plugins (McKinnon)](https://github.com/markmckinnon/Autopsy-Plugins) | none | `2e508a084fb35833938487e9911d6e94a4fb08b1` |
| [autopsy_addon_modules](https://github.com/sleuthkit/autopsy_addon_modules) | none | `e8de887f1b4d14619c860e7292df9ad8d4875912` |
| [Corrobora](https://github.com/Gear-I/Corrobora) | 0.5.0 | `38573d9` |

`sleuthkit/autopsy_python_modules` could not be found on GitHub in December 2026.
No source code was copied from any of them.
