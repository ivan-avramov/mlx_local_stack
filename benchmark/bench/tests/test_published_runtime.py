"""Historical replay files are content-addressed independently of the live lock."""
import pytest

from bench.tests import published_runtime as runtime


def test_archived_lock_rejects_a_changed_byte(tmp_path):
    source = runtime.archived_lock()
    altered = tmp_path / "bench.lock"
    altered.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="digest mismatch"):
        runtime.archived_lock(altered)


def test_archived_lock_rejects_an_incorrect_expected_digest():
    with pytest.raises(ValueError, match="digest mismatch"):
        runtime.archived_lock(expected="0" * 64)
