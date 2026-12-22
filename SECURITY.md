# Security

Pre-Alpha software. Only the latest version on `main` receives fixes.

## Reporting a vulnerability

Report it privately through GitHub's **Security → Report a vulnerability**, if enabled for this
repository, or through <https://www.corroboratechnologies.com/>. Please do not open a public
issue, and never attach real evidence.

## What counts

Evidence files and engine output are treated as untrusted. Of particular interest: evidence that
causes code execution, writes outside the working folder, changes to evidence, wrong results
without a warning, or evidence content in logs.

The design is described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#threat-model).
