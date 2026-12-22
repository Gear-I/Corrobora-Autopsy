import os
import sys

import pytest

from corrobora_engine.models import Availability, OffsetReference, Provenance
from corrobora_engine.provenance import SourceFile
from corrobora_engine.utilities.errors import EngineError
from corrobora_engine.utilities.limits import Limits


def test_provenance_refuses_incomplete_or_unexplained_positions():
    with pytest.raises(ValueError):
        Provenance(Availability.BYTE_EXACT, "x", byte_offset=1)
    with pytest.raises(ValueError):
        Provenance(Availability.RECORD_LEVEL, "x")
    with pytest.raises(ValueError):
        Provenance(Availability.SOURCE_ONLY, "x", OffsetReference.SOURCE_FILE, 0, 1, limitation="y")


def test_symbolic_links_are_refused(tmp_path):
    target = tmp_path / "target"
    target.write_bytes(b"data")
    link = tmp_path / "link"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    with pytest.raises(EngineError) as caught, SourceFile(link, 100):
        pass
    assert caught.value.code == "input_is_link"


@pytest.mark.skipif(sys.platform == "win32", reason="named pipes in folders are POSIX only")
def test_named_pipes_do_not_hang(tmp_path):
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    with pytest.raises(EngineError) as caught, SourceFile(pipe, 100):
        pass
    assert caught.value.code == "input_not_regular"


def test_size_limit_and_directories(tmp_path):
    path = tmp_path / "big"
    path.write_bytes(b"x" * 101)
    with pytest.raises(EngineError) as caught, SourceFile(path, 100):
        pass
    assert caught.value.code == "input_too_large"
    with pytest.raises(EngineError), SourceFile(tmp_path, 100):
        pass


def test_a_change_during_parsing_is_detected(tmp_path):
    path = tmp_path / "file"
    path.write_bytes(b"before")
    with SourceFile(path, 100) as source:
        with path.open("ab") as stream:
            stream.write(b" and after")
        with pytest.raises(EngineError) as caught:
            source.verify_unchanged()
    assert caught.value.code == "input_changed"


@pytest.mark.parametrize("value", [0, -1, True, 10**18, "5", None])
def test_limits_are_validated(value):
    with pytest.raises(EngineError):
        Limits(max_records=value)
