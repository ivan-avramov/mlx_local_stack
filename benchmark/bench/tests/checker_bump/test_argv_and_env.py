"""P16 checker: arm identity of the two serial APC flags, and the two environment fixes."""
from __future__ import annotations

import os
import subprocess
import types
from pathlib import Path

import pytest

from bench import arm_identity as AI
from bench.tests import b2_frozen_support as B2
from bench.tests.r1_identity_frozen import support as R1S

REPO = Path(__file__).resolve().parents[4]
NEW_FLAGS = ("--apc-max-hot", "--apc-memory-limit-gb")
BASE = ["python", "-m", "mlx_vlm.server", "--model", "org/target", "--port", "8091", "--prefill-step-size", "2048",
        "--mtp-verify-ab", "--cache-session-retain-prompt-end", "on"]


def _fp(mod, argv, tmp_path):
    snap = tmp_path / "hub" / "models--org--target" / "snapshots" / "r1"
    snap.mkdir(parents=True, exist_ok=True)
    (snap / "w.bin").write_bytes(b"w")
    return mod.fingerprint(argv, {"hf_path": "org/target"}, hf_home=tmp_path, apc={"router": "0", "worker": "0"})


@pytest.mark.parametrize("flag", NEW_FLAGS)
def test_apc_policy_flag_is_output_determining(flag, tmp_path):
    none = AI.arm_identity_sha256(_fp(AI, BASE, tmp_path))
    one = _fp(AI, BASE + [flag, "1"], tmp_path)
    assert one["flags"][flag] == "1"
    assert _fp(AI, BASE + [f"{flag}=1"], tmp_path) == one
    shas = {none, AI.arm_identity_sha256(one), AI.arm_identity_sha256(_fp(AI, BASE + [flag, "2"], tmp_path))}
    assert len(shas) == 3


@pytest.mark.parametrize("flag", NEW_FLAGS)
def test_apc_policy_flag_still_refuses_when_malformed(flag):
    with pytest.raises(AI.ArmIdentityError, match="has no value"):
        AI.parse_argv(BASE + [flag])
    with pytest.raises(AI.ArmIdentityError, match="duplicate"):
        AI.parse_argv(BASE + [flag, "1", flag, "1"])
    with pytest.raises(AI.ArmIdentityError, match="unknown worker flag"):
        AI.parse_argv(BASE + [flag + "-x", "1"])


def test_fingerprint_without_the_new_flags_is_the_pre_change_one(tmp_path):
    src = subprocess.run(["git", "-C", str(REPO), "show", "f5035c8f2:benchmark/bench/arm_identity.py"],
                         capture_output=True, text=True, check=True).stdout
    before = types.ModuleType("arm_identity_before")
    exec(compile(src, "arm_identity_before", "exec"), before.__dict__)
    assert not set(NEW_FLAGS) & set(before.OUTPUT_VALUE_FLAGS)
    assert before.arm_identity_sha256(_fp(before, BASE, tmp_path)) == AI.arm_identity_sha256(_fp(AI, BASE, tmp_path))


@pytest.mark.parametrize("prior", [None, "/prior/workdir"])
@pytest.mark.parametrize("fails", [False, True])
def test_make_arms_restores_stack_workdir(prior, fails, tmp_path, monkeypatch):
    if prior is None:
        monkeypatch.delenv("STACK_WORKDIR", raising=False)
    else:
        monkeypatch.setenv("STACK_WORKDIR", prior)
    seen = []

    def main(argv):
        seen.append(os.environ["STACK_WORKDIR"])
        if fails:
            raise RuntimeError("boom")
        return 0
    monkeypatch.setattr(R1S.R, "main", main)
    monkeypatch.setattr(R1S, "arm_flags", lambda w: [])
    if fails:
        with pytest.raises(RuntimeError):
            R1S.make_arms({"root": tmp_path}, tmp_path / "arms")
    else:
        assert R1S.make_arms({"root": tmp_path}, tmp_path / "arms") == 0
    assert seen == [str(tmp_path / "workdir")] and os.environ.get("STACK_WORKDIR") == prior


def test_p426_world_sets_its_own_token_and_restores_the_shell(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    with pytest.MonkeyPatch.context() as mp:
        B2.p426_world(tmp_path, mp)
        assert os.environ["HF_TOKEN"] == B2.FAKE_SECRET_40
    assert "HF_TOKEN" not in os.environ
