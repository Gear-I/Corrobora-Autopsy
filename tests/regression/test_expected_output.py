"""Byte-for-byte comparison with reviewed output. See tests/expected/README.md."""

import hashlib
import subprocess
import sys

import pytest
from conftest import EXPECTED, FIXTURES

HASHES = {
    "sample": "9e5ee422278d3579e7361b9aea517fe3b3e2ab27c3b2ea3621a2668a6711ac62",
    "damaged": "f9e226b0edd70e3119d73478fc682a8b46bae323982f9f4d86820ef4350cdea1",
}


@pytest.mark.parametrize(("name", "code"), [("sample", 0), ("damaged", 3)])
def test_output_matches(run_engine, name, code):
    path = FIXTURES / f"{name}.crbdemo"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == HASHES[name]
    result = run_engine("analyze", "--parser", "synthetic-demo", "--input", path)
    assert result.code == code
    assert result.stdout == (EXPECTED / f"{name}.json").read_bytes()


def test_fixtures_can_be_rebuilt():
    import demo_builder

    assert (FIXTURES / "sample.crbdemo").read_bytes() == demo_builder.sample()
    assert (FIXTURES / "damaged.crbdemo").read_bytes() == demo_builder.damaged_sample()


def test_builder_creates_a_new_folder(tmp_path):
    folder = tmp_path / "new folder" / "demo"
    subprocess.run([sys.executable, FIXTURES / "demo_builder.py", folder], check=True)
    assert (folder / "sample.crbdemo").read_bytes() == (FIXTURES / "sample.crbdemo").read_bytes()
    assert (folder / "damaged.crbdemo").read_bytes() == (FIXTURES / "damaged.crbdemo").read_bytes()
