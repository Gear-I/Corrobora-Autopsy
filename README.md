# Corrobora for Autopsy

**Transparent, Traceable, and Reproducible Digital Forensics**

Open-source plugins for the [Autopsy](https://www.autopsy.com/) digital forensics platform that
show where every reported value came from: which file, which bytes, and how they were read.

> **Pre-Alpha. Not for casework.** One plugin exists so far. No independent examiner has tested it.
> Test versions are published on the [releases page](https://github.com/Gear-I/Corrobora-Autopsy/releases). **[Testers wanted](#help-with-testing).**

## Plugins

| Plugin | What it is for | Status |
|---|---|---|
| **[Corrobora Artifact Analyzer](#corrobora-artifact-analyzer)** | File times in the NTFS `$MFT` | **Works**, v0.3.0, Pre-Alpha, for testing only |
| Corrobora Evidence Provenance | Where reported values come from | Idea, not started |
| Corrobora ESE Explorer | ESE databases, used by Windows and its programs | Idea, not started |
| Corrobora Mobile Analyzer | Data from mobile devices | Idea, not started |
| Corrobora Chat Analyzer | Chat messages | Idea, not started |
| Corrobora Chromium Analyzer | Data from Chromium-based browsers | Idea, not started |
| Corrobora Artifact Validator | Checking artifact results | Idea, not started |

The ideas have a name and a subject, but no fixed scope, date or code. The current plugin comes
first: see the [roadmap](docs/ROADMAP.md).

## Corrobora Artifact Analyzer

Windows keeps two sets of times for each file in the NTFS `$MFT`. This ingest module lists the files
whose two *created* times differ by more than 2 seconds.

**A difference is an observation, not a sign of manipulation.** Moving files from another disk with
Explorer or unpacking a ZIP can cause it. A file that is not listed is not cleared either: renaming it
after its time was changed can remove the difference.

| Result in Autopsy | Shows |
|---|---|
| Corrobora $MFT Burst of Differences | Groups of differing files created close together. Start here |
| Corrobora $MFT Created Time Difference | One entry per file name that differs, with all its times |
| Corrobora $MFT Summary | What became of every record in the `$MFT` |
| Corrobora Processing Issue | Damaged, unreadable or left-out data |
| Corrobora SYNTHETIC Demo Record (Not Evidence) | Invented records for trying the plugin |

- Every value has its byte offset, length and raw bytes, tied to the source file's SHA-256.
- Everything runs offline, in a processing engine separate from Autopsy.
- Running it again adds no duplicates.

More: [supported artifacts](docs/ARTIFACT_SUPPORT.md) and [limitations](docs/LIMITATIONS.md).

### Requirements

- Windows 11 x64 with Autopsy 4.23.1. Other combinations are untested; see
  [compatibility](docs/COMPATIBILITY.md).
- No Python installation. The package contains the engine.

### Install and use

Download the Windows ZIP from the [releases page](https://github.com/Gear-I/Corrobora-Autopsy/releases) and follow the [installation](docs/INSTALLATION.md).
If no release is listed there yet, [build it from source](docs/DEVELOPMENT.md#build-and-package).

### Validation status

| Checked on | Result |
|---|---|
| Synthetic data | Automated tests on Windows and Linux. Cancelled runs and full drives tried in Autopsy |
| Two small test disks written by Windows 11, with every action logged | Same times as MFTECmd and `istat` |
| One real Windows disk, about 800,000 records | Same times as MFTECmd |
| Nine public `$MFT` files, among them Windows 10, 11 and Server | Same names and times as MFTECmd, except in 14 damaged records |
| One complete public Windows 10 disk, run through Autopsy | Same names and times as MFTECmd |

All checks were made by the developer. Not done: an independent examiner, everyday computers other
than one, Autopsy on Linux. [Validation](docs/VALIDATION.md) lists what was tested, how, and
what is still open. Passing tests are not forensic validation.

### Help with testing

Examiners who try it on other computers and tell us what they see help most.

1. Download `Corrobora-Test-Files` from the same release. It has invented files and a step-by-step list.
2. Work through the [test list](docs/WINDOW_TEST.md), about 45 minutes. Parts of it are useful too.
3. Send the result with the *Test report* form under
   [Issues](https://github.com/Gear-I/Corrobora-Autopsy/issues/new/choose). It is public.

**Use test data only**, on a computer that is not used for casework.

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
