"""Shared test helpers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "CorroboraArtifactAnalyzer"
SCHEMAS = ROOT / "src" / "corrobora_engine" / "schemas"
FIXTURES = ROOT / "tests" / "fixtures"
EXPECTED = ROOT / "tests" / "expected"

# The plugin's modules sit side by side once packaged; reproduce that here.
for folder in (ROOT / "src", FIXTURES, PLUGIN, SCHEMAS):
    sys.path.insert(0, str(folder))


class Run:
    def __init__(self, process: subprocess.CompletedProcess[bytes]) -> None:
        self.code = process.returncode
        self.stdout = process.stdout
        self.stderr = process.stderr.decode("utf-8", "replace")

    @property
    def document(self) -> dict:
        return json.loads(self.stdout)


@pytest.fixture(scope="session")
def engine_command() -> list[str]:
    """The packaged engine if CORROBORA_ENGINE_EXE is set, otherwise the source."""
    executable = os.environ.get("CORROBORA_ENGINE_EXE")
    return [executable] if executable else [sys.executable, "-m", "corrobora_engine"]


@pytest.fixture
def run_engine(engine_command):
    def run(*arguments: object) -> Run:
        environment = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        command = engine_command + [str(item) for item in arguments]
        return Run(subprocess.run(command, capture_output=True, env=environment, timeout=60))

    return run


@pytest.fixture
def analyze(run_engine, tmp_path):
    """Write bytes to a file with an awkward name and analyze it."""

    def run(data: bytes) -> Run:
        path = tmp_path / "caf\u00e9 \u65e5\u672c.crbdemo"
        path.write_bytes(data)
        return run_engine("analyze", "--parser", "synthetic-demo", "--input", path)

    return run
