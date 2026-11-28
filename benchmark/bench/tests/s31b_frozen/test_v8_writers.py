"""S31-P6: both v8 writers (`p426_freeze v8`: `cmd_v8` for tg1 and `cmd_v8_tg2`) record the MEASURED toolchain grader image id.

`bench.toolchain` is mocked at its docker boundary (`docker_image_id`; `grader_image_id()` goes through it): no docker, no
network. The fixtures are the existing freeze suites' own (a passing tg1 v8 freeze: test_b2_frozen_s8_freeze; a passing tg2 v8
freeze: test_m76_b4b1_impl_wave2) with only `build_inputs()` varied.

Class of each test (comment above it): NEW = new behaviour, fails on the baseline by design; INVARIANT = holds before and after.
"""
from __future__ import annotations

import json
import re

import pytest

from bench import p426_freeze as fz
from bench import toolchain
from bench.tests import b2_frozen_support as BS
from bench.tests import test_b2_frozen_s8_freeze as T1
from bench.tests import test_m76_b4b1_impl_wave2 as T2

MEASURED = "sha256:" + "a" * 64
TYPED_OTHER = "sha256:" + "b" * 64
WRITERS = ["tg1", "tg2"]


class Toolchain:
    """The mocked docker boundary: returns `answer`, or raises it when it is an exception; counts the calls."""

    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def __call__(self, *a, **k):
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def docker(monkeypatch):
    def install(answer=MEASURED):
        tc = Toolchain(answer)
        monkeypatch.setattr(toolchain, "docker_image_id", tc)
        # the suite's conftest replaces `grader_image_id` itself (session scope); route it back through the mocked docker seam
        monkeypatch.setattr(toolchain, "grader_image_id", lambda: toolchain.docker_image_id())
        return tc
    return install


def _ops(base, typed):
    """`base` (a FreezeOps class of either fixture) whose build inputs carry `typed` as grader_image_id (None = absent)."""
    class Ops(base):
        def build_inputs(self):
            inputs = super().build_inputs()
            if typed is None:
                inputs.pop("grader_image_id", None)
            else:
                inputs["grader_image_id"] = typed
            return inputs
    return Ops


def _pins_fixture(tmp_path, monkeypatch):
    """The fork's `pins.json` lives in a submodule that a bare worktree lacks: a stand-in with the entry the fixtures read."""
    snap = dict(hf_path=BS.HF, revision="r" * 40, files={"model.safetensors": "1" * 64})
    pins = tmp_path / "pins-fixture.json"
    pins.write_text(json.dumps({BS.MODEL: dict(target=snap, drafter=dict(snap, hf_path=BS.DRAFTER))}))
    monkeypatch.setattr(BS, "PINS", pins)


def run_writer(writer, tmp_path, monkeypatch, typed, *, patch=None):
    """One passing v8 freeze of `writer` with `typed` as the build inputs' grader image id (`patch`: a further `build_inputs`
    edit, `inputs -> None`). -> (rc, stderr, v8 path)."""
    def with_patch(base):
        ops = _ops(base, typed)

        class Patched(ops):
            def build_inputs(self):
                inputs = super().build_inputs()
                if patch:
                    patch(inputs)
                return inputs
        return Patched
    if writer == "tg1":
        monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
        _pins_fixture(tmp_path, monkeypatch)
        cls = with_patch(T1.FreezeOps)
        return T1._v8(tmp_path, ops_factory=lambda o, n: cls(o, n))
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path))
    return _tg2_round_trip(tmp_path, with_patch(T2.FreezeOps)())


def _tg2_round_trip(wd, ops):
    """`test_m76_b4b1_impl_wave2._round_trip` with the v8 freeze's ops injected (the rehearsal and positives as there)."""
    import contextlib
    import io
    wts = T2._worktrees(wd)
    kv = ["--lever", "kv", "--corpus", "tg2", "--pair", "n16,x", "--arm-worktree", f"n16={wts['n16']}",
          "--arm-worktree", f"x={wts['x']}"]
    rec = wd / "run"
    manifest = rec / "rehearsal_manifest.json"
    assert T2._freeze(["rehearsal", *kv, "--out-root", str(wd / "m76/p426/rehearsal.tg2/r"), "--out", str(manifest),
                       "--frozen-prompt-date", T2.DATE], T2.FreezeOps()) == 0
    r2 = T2._rehearsal_leg(wd, "tg2-m76-x-rehearsal-r2.a1", "INVALID", manifest, inject="reconcile-mismatch", elapsed=300.0)
    r3 = T2._rehearsal_leg(wd, "tg2-m76-n16-rehearsal-r3.a1", "VALID", manifest, inject="stall-kill", elapsed=200.0)
    rc, pos = T2._positives(wd, T2.PosOps())
    assert rc == 0
    v8 = rec / "v8_base.json"
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = T2._freeze(["v8", *kv, "--rehearsal-manifest", str(manifest), "--r2", str(r2), "--r3", str(r3), "--positives", str(pos),
                         "--out", str(v8)], ops)
    return rc, err.getvalue(), v8


def refused_lines(err):
    return [ln for ln in err.splitlines() if ln.startswith("REFUSED: ")]


def names(text, image_id):
    """The refusal names an image id: whole, or its leading 12 hex digits."""
    return image_id in text or image_id[len("sha256:"):][:12] in text


# ------------------------------------------------------------------------------------------------------------ the happy paths
# INVARIANT: a typed id equal to the measured one -> the record carries it (and the two ids of v8 stay distinct fields)
@pytest.mark.parametrize("writer", WRITERS)
def test_a_typed_id_equal_to_the_measured_one_is_recorded(writer, tmp_path, monkeypatch, docker):
    tc = docker(MEASURED)
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, MEASURED)
    assert rc == 0, err
    rec = json.loads(out.read_text())
    assert rec["kind"] == fz.KIND_V8 and rec["grader_image_id"] == MEASURED
    if writer == "tg2":
        assert rec["tg2_image_id"] != MEASURED and rec["tg2_image_id"].startswith("sha256:")      # the tg2 grader's id: untouched
    assert tc.answer == MEASURED


# NEW: the record carries the MEASURED id; an absent typed id is accepted (not required any more)
@pytest.mark.parametrize("writer", WRITERS)
def test_an_absent_typed_id_is_accepted_and_the_measured_id_is_recorded(writer, tmp_path, monkeypatch, docker):
    tc = docker(MEASURED)
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, None)
    assert rc == 0, err
    assert json.loads(out.read_text())["grader_image_id"] == MEASURED
    assert tc.calls >= 1


# NEW: the id is measured, never copied — the typed-equal case measured too (the helper is on every path)
@pytest.mark.parametrize("writer", WRITERS)
def test_the_toolchain_is_measured_on_every_v8_freeze(writer, tmp_path, monkeypatch, docker):
    tc = docker(MEASURED)
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, MEASURED)
    assert rc == 0, err
    assert tc.calls >= 1


# ------------------------------------------------------------------------------------------------------------ the refusals
# NEW: a typed id that differs from the measured one -> `REFUSED:` naming both ids, exit 2, nothing written, no traceback
@pytest.mark.parametrize("writer", WRITERS)
def test_a_mismatched_typed_id_refuses_naming_both(writer, tmp_path, monkeypatch, docker):
    docker(MEASURED)
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, TYPED_OTHER)
    assert rc == 2, err
    lines = refused_lines(err)
    assert lines and "Traceback" not in err
    assert any(names(ln, MEASURED) and names(ln, TYPED_OTHER) for ln in lines), lines
    assert not out.exists()


# NEW: a typed id of the wrong kind (a non-string) differs from the measured id -> refused, not recorded
@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("typed", [12345, ["x"]], ids=["int", "list"])
def test_a_typed_id_of_another_type_is_refused(writer, typed, tmp_path, monkeypatch, docker):
    docker(MEASURED)
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, typed)
    assert rc == 2 and refused_lines(err) and "Traceback" not in err
    assert not out.exists()


# NEW: a ToolchainError (no docker, a missing image, a malformed answer) is a refusal — the CLI's REFUSED / exit 2, never a
# traceback and never a silent fallback to the typed id — with a typed id or without one
@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("typed", [MEASURED, None], ids=["typed", "absent"])
@pytest.mark.parametrize("message", ["cannot inspect grader image aider-benchmark: FileNotFoundError",
                                     "grader image aider-benchmark is missing or unreadable (rc 1)"])
def test_a_toolchain_error_is_a_refusal(writer, typed, message, tmp_path, monkeypatch, docker):
    docker(toolchain.ToolchainError(message))
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, typed)
    assert rc == 2, err
    lines = refused_lines(err)
    assert len(lines) >= 1 and "Traceback" not in err
    assert not out.exists()


# NEW: the real `docker_image_id` path — a missing docker binary and a malformed answer — surfaces as the same refusal
# (the subprocess seam, not the id helper, is mocked)
@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("failure", ["no-docker", "malformed", "non-zero"])
def test_the_real_docker_failures_are_refusals(writer, failure, tmp_path, monkeypatch):
    class Done:
        def __init__(self, rc, out):
            self.returncode, self.stdout = rc, out

    def run(cmd, **kw):
        assert cmd[:3] == ["docker", "image", "inspect"]          # never anything else, and never a real process
        if failure == "no-docker":
            raise FileNotFoundError("docker")
        return Done(0, "not-an-id\n") if failure == "malformed" else Done(1, "")
    real = toolchain.docker_image_id
    monkeypatch.setattr(toolchain, "docker_image_id", lambda image=toolchain.GRADER_IMAGE, run_=run: real(image, run=run_))
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, MEASURED)
    assert rc == 2 and refused_lines(err) and "Traceback" not in err
    assert not out.exists()


# ------------------------------------------------------------------------------------------------------- the freeze unchanged
# INVARIANT: every other refusal of the v8 freeze still refuses (a failed precondition names itself, nothing written)
def test_other_v8_refusals_are_unchanged(tmp_path, monkeypatch, docker):
    docker(MEASURED)
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))

    def checks(kind, **inputs):
        return ["production tree: src/mlx-vlm at the gitlink differs from the production ref under mlx_vlm/"] if kind == "v8" else []
    _pins_fixture(tmp_path, monkeypatch)
    cls = _ops(T1.FreezeOps, MEASURED)
    rc, err, out = T1._v8(tmp_path, checks=checks, ops_factory=lambda o, n: cls(o, n))
    assert rc == 2 and any("production tree" in ln for ln in refused_lines(err)) and not out.exists()


# INVARIANT: a typed id of the right value does not hide a missing stack suite receipt etc. — the other build-input problems
# still refuse (the id is the only requirement dropped)
@pytest.mark.parametrize("writer", WRITERS)
def test_the_other_required_build_inputs_are_still_required(writer, tmp_path, monkeypatch, docker):
    docker(MEASURED)
    rc, err, out = run_writer(writer, tmp_path, monkeypatch, MEASURED, patch=lambda i: i.pop("stack_suite_receipt_sha256"))
    assert rc == 2 and any("stack_suite_receipt_sha256" in ln for ln in refused_lines(err)), err
    assert not out.exists()
