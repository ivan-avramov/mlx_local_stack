"""L8 (session 38): the A/A panel fixtures' git helper retries only git's EINVAL temporary-file transient (Apple Git under
concurrent load), a bounded number of times; any other failure raises at once with git's stderr."""

from __future__ import annotations

import subprocess
import types

import pytest

from bench.tests.s34_aa_panel import aa_world as W

TRANSIENT = b"error: unable to create temporary file: Invalid argument\nfatal: Unable to add (null) to database\n"


def _script(monkeypatch, results):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        rc, err = results[min(len(calls), len(results)) - 1]
        return types.SimpleNamespace(returncode=rc, stdout=b"oid\n" if rc == 0 else b"", stderr=err)

    monkeypatch.setattr(W.subprocess, "run", run)
    return calls


def test_the_einval_transient_is_retried_and_succeeds_and_the_recovery_is_reported(monkeypatch, tmp_path, capsys):
    calls = _script(monkeypatch, [(128, TRANSIENT), (0, b"")])
    assert W.git(tmp_path, "hash-object", "-w", "--stdin", input=b"x") == b"oid\n"
    assert len(calls) == 2 and "L8" in capsys.readouterr().err


def test_the_transient_is_not_retried_on_other_subcommands(monkeypatch, tmp_path):
    """Cold read R2: only `hash-object -w` replays safely (a `commit` may have run hooks before its object write)."""
    calls = _script(monkeypatch, [(128, TRANSIENT), (0, b"")])
    with pytest.raises(subprocess.CalledProcessError):
        W.git(tmp_path, "commit", "-q", "-m", "x")
    assert len(calls) == 1


def test_a_persistent_transient_fails_after_the_bound(monkeypatch, tmp_path):
    calls = _script(monkeypatch, [(128, TRANSIENT)])
    with pytest.raises(subprocess.CalledProcessError) as exc:
        W.git(tmp_path, "hash-object", "-w", "--stdin", input=b"x")
    assert len(calls) == W.GIT_TRANSIENT_RETRIES and b"Invalid argument" in exc.value.stderr


def test_any_other_failure_raises_at_once_with_stderr(monkeypatch, tmp_path):
    calls = _script(monkeypatch, [(128, b"fatal: not a git repository\n")])
    with pytest.raises(subprocess.CalledProcessError) as exc:
        W.git(tmp_path, "rev-parse", "HEAD")
    assert len(calls) == 1 and b"not a git repository" in exc.value.stderr
