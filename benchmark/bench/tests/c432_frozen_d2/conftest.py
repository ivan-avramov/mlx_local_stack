"""Delivery 2 adapters: bind the frozen delivery-1 harness (`bench.tests.c432_frozen.toy`) to the candidate's real interfaces.

The frozen tests are not edited; the three guessed interfaces are replaced here (and only here), then the frozen test modules
are re-collected by the `test_adapted_*.py` files of this directory:

* approvals: a toy `stack_gate_lanes.json` (workers 2) in the toy tree; `approve` records `bench.stack_lanes hash` output as the
  module's `closure_sha256`; `mark_serial` records a serial entry (reason `docker` -> class `a`).
* the Docker probe: the candidate probes with a `docker info` CLI (first `docker` on PATH), not with HTTP on `$DOCKER_HOST`.
  A fake `docker` on PATH answers `24.0.0` unless `<dirname of $DOCKER_HOST>/cli-down` exists; `FakeDocker.stop/start` toggle it.
* the gate sets `MLX_STACK_GATE_DOCKER=required`; the toy runs set it too.
"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from bench.tests.c432_frozen import toy

FAKEBIN = Path(tempfile.mkdtemp(prefix="c432bin"))
atexit.register(shutil.rmtree, FAKEBIN, True)
(FAKEBIN / "docker").write_text(
    '#!/bin/sh\nd=$(dirname "${DOCKER_HOST#unix://}")\n'
    'if [ -z "$DOCKER_HOST" ] || [ -e "$d/cli-down" ]; then echo "Cannot connect to the Docker daemon" >&2; exit 1; fi\n'
    'echo 24.0.0\n')
(FAKEBIN / "docker").chmod(0o755)

CLASS_OF_REASON = {"docker": "a", "process": "b", "port": "c", "path": "d", "clock": "e"}
POLICY = "bench/stack_gate_lanes.json"


toy_policy = toy.toy_policy      # delivery 7: the v2 policy and the two-level approve live in the shared harness
approve = toy.approve


def mark_serial(bench, reason, *modules):
    doc = toy_policy(bench)
    for m in modules:
        file = toy.module_path(m)
        doc["approved"].pop(file, None)
        doc["serial"][file] = {"class": CLASS_OF_REASON[reason], "reason": f"toy {reason}"}
    toy_policy(bench, **doc)


_original_env = toy._tool_env


def tool_env(bench):
    env = _original_env(bench)
    env["PATH"] = str(FAKEBIN) + os.pathsep + env["PATH"]
    env["MLX_STACK_GATE_DOCKER"] = "required"
    return env


_stop, _start = toy.FakeDocker.stop, toy.FakeDocker.start


def stop(self):
    (self.dir / "cli-down").touch()
    return _stop(self)


def start(self):
    (self.dir / "cli-down").unlink(missing_ok=True)
    return _start(self)


toy.approve, toy.mark_serial, toy._tool_env = approve, mark_serial, tool_env
toy.FakeDocker.stop, toy.FakeDocker.start = stop, start


@pytest.fixture(autouse=True)
def _fake_docker_on_path(monkeypatch):
    monkeypatch.setenv("PATH", str(FAKEBIN) + os.pathsep + os.environ["PATH"])
