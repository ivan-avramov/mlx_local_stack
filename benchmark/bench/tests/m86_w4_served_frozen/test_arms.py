"""make-arms / prove-arms (spec §Arms). Classes: [new] new behaviour, [inv] invariant, [fix] failure the spec fixes.

Delivery 1, test-writer. The argv shape below is a GUESS (the brief fixes only the subcommand names).
"""
import json

import pytest

from . import support as S


def guess_prove_argv(arms, out):
    """GUESS: `prove-arms --repo R --base SHA --arm X=DIR --arm V=DIR --arm VT=DIR --out FILE`; exit 0 + FILE iff proven."""
    argv = ["prove-arms", "--repo", arms.repo, "--base", arms.base, "--out", out]
    for a, d in arms.dirs.items():
        argv += ["--arm", f"{a}={d}"]
    return argv


def guess_make_argv(arms, out_dir):
    """GUESS: `make-arms --repo R --base SHA --out-dir D --entry MODEL`; the accepted fork commits are the spec's fixed ones."""
    return ["make-arms", "--repo", arms.repo, "--base", arms.base, "--out-dir", out_dir, "--entry", S.MODEL]


def prove(arms, tmp_path):
    out = tmp_path / "proof.json"
    r = S.run_module(guess_prove_argv(arms, out))
    return r, out


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (--arm X=DIR); replaced by d3 test_prove_arms_accepts_the_built_arms")
def test_correct_arms_are_proven_and_facts_recorded(tmp_path):  # [new]
    arms = S.Arms(tmp_path)
    r, out = prove(arms, tmp_path)
    assert r.returncode == 0, r.stderr
    text = out.read_text()
    json.loads(text)
    for a in ("X", "V", "VT"):
        assert arms.head(a) in text, f"proof must record arm {a}'s commit"
    assert arms.base in text


@pytest.mark.parametrize("why,mutate", [
    ("extra changed file", {"VT": lambda d: (d / "NOTES.md").write_text("extra\n")}),
    ("extra changed file on X", {"X": lambda d: (d / "README.md").write_text("edited\n")}),
    ("field beyond the allowed one (VT)", {"VT": lambda d: (d / "main_models.yaml").write_text(
        (d / "main_models.yaml").read_text().replace("kv_bits: 4", "kv_bits: 8"))}),
    ("field beyond the allowed one (X)", {"X": lambda d: (d / "main_models.yaml").write_text(
        (d / "main_models.yaml").read_text().replace("kv_bits: 4", "kv_bits: 3"))}),
    ("V carries the VT key", {"V": lambda d: (d / "main_models.yaml").write_text(
        (d / "main_models.yaml").read_text().replace("    tq4_attention: m72_v1\n",
                                                     "    tq4_attention: m72_v1\n    tq4_exact_verify_below: 65536\n"))}),
    ("wrong threshold", {"VT": lambda d: (d / "main_models.yaml").write_text(
        (d / "main_models.yaml").read_text().replace("65536", "32768"))}),
    ("X keeps m72_v1", {"X": lambda d: (d / "main_models.yaml").write_text(
        (d / "main_models.yaml").read_text().replace("m72_exact", "m72_v1"))}),
])
@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (vacuous pass: argparse exit 2); replaced by d3 test_prove_arms_refuses_a_wrong_diff")
def test_arm_proof_refuses_a_wrong_diff(tmp_path, why, mutate):  # [fix] the arm drifts from "changes only (i) and (ii)"
    arms = S.Arms(tmp_path, mutate=mutate)
    r, out = prove(arms, tmp_path)
    assert r.returncode != 0, why
    assert not out.exists(), f"{why}: no proof file may be written"


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (vacuous pass); gitlink refusal is in candidate test_m86_w4_served_impl.py, no d2/d3 twin")
def test_arm_proof_refuses_a_wrong_gitlink(tmp_path):  # [fix]
    def bad(d):
        S._git(d, "update-index", "--add", "--cacheinfo", f"160000,{'c' * 40},mlx-vlm")
    arms = S.Arms(tmp_path, mutate={"V": bad})
    r, out = prove(arms, tmp_path)
    assert r.returncode != 0 and not out.exists()


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (vacuous pass); replaced by d3 test_prove_arms_refuses_two_parents")
def test_arm_proof_refuses_two_parents(tmp_path):  # [fix] "one parent"
    arms = S.two_parent_arm(tmp_path)
    r, out = prove(arms, tmp_path)
    assert r.returncode != 0 and not out.exists()


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed (vacuous pass); the --arms-dir layout has no 'missing arm' option, candidate tests cover it")
def test_arm_proof_refuses_a_missing_arm(tmp_path):  # [inv] fail closed
    arms = S.Arms(tmp_path)
    argv = [a for a in guess_prove_argv(arms, tmp_path / "p.json")]
    i = argv.index(f"VT={arms.dirs['VT']}")
    del argv[i - 1:i + 1]
    assert S.run_module(argv).returncode != 0


@pytest.mark.skip(reason="RETIRED (delivery 3): argv guessed; make-arms is in candidate test_m86_w4_served_impl.py, no d2/d3 twin")
def test_make_arms_builds_arms_that_prove(tmp_path):  # [new]
    base = S.Arms(tmp_path / "w", build_arms=False)
    out_dir = tmp_path / "arms"
    r = S.run_module(guess_make_argv(base, out_dir))
    assert r.returncode == 0, r.stderr
    dirs = {a: p for a in ("X", "V", "VT") for p in sorted(out_dir.iterdir()) if p.name.upper().endswith(a) or p.name.endswith(f"_{a}")}
    assert set(dirs) == {"X", "V", "VT"}, f"expected one worktree per arm under {out_dir}: {sorted(p.name for p in out_dir.iterdir())}"
    base.dirs = dirs
    r2, out = prove(base, tmp_path)
    assert r2.returncode == 0, r2.stderr
