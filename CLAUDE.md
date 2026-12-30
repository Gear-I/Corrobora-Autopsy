# CLAUDE.md

Development rules for Corrobora for Autopsy. They apply to every change, however it is written.

## Forensic accuracy

- Do not fabricate forensic interpretations, test results, byte offsets, API methods, artifact
  structures or compatibility claims.
- Do not assume artifact paths or formats without evidence. Validate structures against real or
  controlled datasets.
- Report observations. Leave conclusions to the examiner.
- An unknown value is `null` with a reason, never a guess.
- **Stop and report** unresolved forensic accuracy concerns.

## Evidence

- Evidence is read-only. Hash it before use. Report every mismatch, skip and failure.
- Never commit or paste real case data.
- New tests use public test images only, not synthetic data. Name the image by link and SHA-256, and
  check the hash before use. Never commit the image or its contents. A test whose image is missing is
  reported as skipped. The synthetic tests that already exist stay.
- `Corrobora-Plugin-Tests/` is a local Autopsy case. Do not touch or commit it.
- Everything runs offline: no telemetry, cloud services or downloads at run time.

## Code

- Inspect existing code first. Preserve existing functionality. Prefer small, reviewable changes.
- Verify Autopsy APIs against the source code of the supported release (see
  `docs/ARCHITECTURE.md`) before using them.
- `plugins/**` and `corrobora_schema_validator.py` must stay valid **Python 2.7**. Parsing belongs
  in the Python 3 engine.
- The engine has no run-time dependencies. A new one needs a stated reason and a licence check.
- Changing the JSON contract means changing its version, both schemas and the documentation.
- No `shell=True`, no direct access to the case database.
- Add tests for new functionality. Never skip or weaken a test to make it pass.
- Document limitations and assumptions, and keep the README in step.

## Process

- Review generated code before committing.
- Do not commit, push, open issues or publish releases without approval.
- Do not modify other repositories. Do not contact upstream maintainers.
- Say which validation level was reached (`docs/VALIDATION.md`). CI is not forensic validation.
- Phase 2 needs an approved artifact (`docs/ARTIFACT_SELECTION.md`).

## Commands

```
python -m pip install -e ".[dev,build]"
python -m pytest
ruff check .
python scripts/build_engine.py && python scripts/package_plugin.py
python scripts/verify_in_autopsy.py --autopsy <autopsy64.exe> --work <new folder>
```
