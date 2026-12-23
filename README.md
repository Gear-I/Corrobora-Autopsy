# Corrobora for Autopsy

**Transparent, Traceable, and Reproducible Digital Forensics**

Open-source plugins for the [Autopsy](https://www.autopsy.com/) digital forensics platform that
show where every reported value came from: which file, which bytes, and how they were read.

> **Pre-Alpha (v0.3.0, unreleased).** The first plugin, Corrobora Artifact Analyzer, compares file
> times in the NTFS `$MFT`. Its results have been checked on synthetic data and on one real disk. It is
> not suitable for casework.

## What works today

- Lists the files whose *created* time differs between `$STANDARD_INFORMATION` and `$FILE_NAME` in
  the NTFS `$MFT`. It reports the difference and draws no conclusion from it.
- Groups those files into bursts of activity, so that thousands of differences from one software
  installation do not hide the rest.
- An Autopsy ingest module that passes files to a separate, offline processing engine and imports
  the results.
- Byte offset, length and raw bytes for every value, tied to the source file's SHA-256.
- Damaged or unreadable data is reported in the case, not skipped silently.
- Running it again adds no duplicates.

| | |
|---|---|
| Supported artifacts | NTFS `$MFT` created times, and synthetic demo records ([details](docs/ARTIFACT_SUPPORT.md)) |
| Planned | [Roadmap](docs/ROADMAP.md) |

## Requirements

- Windows 11 x64 with Autopsy 4.23.1. Other combinations are untested; see
  [compatibility](docs/COMPATIBILITY.md).
- No Python installation. The package contains the engine.

## Install and use

See [installation](docs/INSTALLATION.md). There is no download yet; the package has to be
[built from source](docs/DEVELOPMENT.md#build-and-package).

## Validation status

Tested with synthetic data. Run once on a real disk image, which held no file the plugin reads, so
**it has never parsed real evidence.** [Validation](docs/VALIDATION.md) lists what was tested, how, and
what is still open. Passing tests are not forensic validation.

## Documentation

| | |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Design, JSON contract, exit codes |
| [Provenance](docs/PROVENANCE.md) | What each field means and how it is derived |
| [Limitations](docs/LIMITATIONS.md) | Known gaps and default limits |
| [Development](docs/DEVELOPMENT.md) | Tests, builds, adding a parser |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). **Never attach real evidence
or case data** to an issue or pull request.

## License

[Apache License 2.0](LICENSE). Packages include other components, listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Disclaimer

An independent project by Dielle De Noon,
[Corrobora Technologies LLC](https://www.corroboratechnologies.com/). It is not affiliated with or
endorsed by Autopsy, The Sleuth Kit or their maintainers. It has not been certified or accepted by
any court or standards body.
