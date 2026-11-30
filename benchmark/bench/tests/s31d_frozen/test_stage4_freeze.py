"""S31-P13 acceptance 4: the stage-4 freeze checks, on real temporary git repositories (hermetic): main M (the shipped entry = X) ->
base B (N16: only the entry's `kv_bits` 0 / `tq4_attention` removed) -> sibling arm commits X and V on B.

Refuses: an X whose entry differs from the shipped entry (every key, KV keys included; compared as a parsed-YAML hash, comments
excluded), a V that differs from X beyond `tq4_attention`, an N16 that is not the base commit itself, and a tg1 v8 naming other commits
than the Wave 1 record. Also the three-arm Wave 1 record and the stage stamp.

[INV] passes on the baseline (fixture validity: the world is a legal stage-3 (x, v) pair); [NEW] needs the assumed surface (see
`support`) and fails on the baseline."""
from __future__ import annotations

import pytest

from bench import p426_freeze as fz
from bench import p426_plan as PL
from bench.tests.s31d_frozen import support as T
from bench.tests.test_m76_b3_impl_lever import kv_record

ENTRY = T.ENTRY
PAIR = ("x", "v")


def pair_problems(w, **kw):
    return PL.kv_pair_commit_problems(w.roots["x"], w.roots["v"], PAIR, ENTRY, stage=4, main_root=w.main, **kw)


def arm_problems(w, arm, **kw):
    record = {f"stack_head_{a}": c for a, c in w.heads.items()}
    return PL.kv_arm_commit_problems(record, arm, w.roots[arm], ENTRY, stage=4, main_root=w.main, **kw)


def mutated(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


# ------------------------------------------------------------------------------------------------ fixture validity (baseline)
def test_inv_the_world_is_a_legal_stage3_pair_on_the_baseline(tmp_path):
    """[INV] siblings X and V on the base, the registry deltas the F45 one-edit arms have: the baseline's pair check passes, and each
    arm passes the baseline's arm check against the recorded base."""
    w = T.Stage4Repo(tmp_path)
    assert PL.kv_pair_commit_problems(w.roots["x"], w.roots["v"], PAIR, ENTRY) == []
    record = {"stack_head_n16": w.base}
    for arm in ("n16", "x", "v"):
        assert PL.kv_arm_commit_problems(record, arm, w.roots[arm], ENTRY) == [], arm


def test_inv_the_shipped_registry_is_x_modulo_comments(tmp_path):
    """[INV] fixture: parsed, the shipped entry equals X's (the stage-4 premise), and the base differs from main in the two KV lines only."""
    from bench.p426_leg import _models, _same

    w = T.Stage4Repo(tmp_path)
    shipped = _models(T.shipped_text())[0][ENTRY]
    assert _same(shipped, _models(T.fixture_text("x"))[0][ENTRY])
    base = _models(T.fixture_text("n16"))[0][ENTRY]
    assert {k for k in set(shipped) | set(base) if not _same(shipped.get(k), base.get(k))} == {"kv_bits", "tq4_attention"}
    assert T.git(w.repo, "rev-parse", f"{w.base}^") == w.m


# ------------------------------------------------------------------------------------------------ the happy path
def test_new_stage4_pair_and_three_arm_checks_accept_the_shipped_x_v_world(tmp_path):
    """[NEW] X = the shipped entry, V = X + `tq4_attention: m72_v1`, N16 = the base: no problem, for the pair and for each of the three
    arms of the Wave 1 record."""
    w = T.Stage4Repo(tmp_path)
    assert pair_problems(w) == []
    for arm in ("n16", "x", "v"):
        assert arm_problems(w, arm) == [], arm


def test_new_comments_never_matter_to_the_shipped_hash(tmp_path):
    """[NEW] the canonical hash is over the parsed entry: a changed or added comment in main (entry or elsewhere) is not a difference."""
    """Amended (delivery 3): the base is main with ONLY the KV edit, comments untouched — so main's appended comment is carried by the
    base and both arms; only the shipped entry's own trailing comment differs from X's line, and X still equals the shipped hash."""
    appended = "\n# appended comment\n"
    text = mutated(T.shipped_text(), "    tq4_attention: m72_exact", "    tq4_attention: m72_exact   # a new trailing comment") + appended
    w = T.Stage4Repo(tmp_path, shipped=text, base_text=T.fixture_text("n16") + appended, x_text=T.fixture_text("x") + appended,
                     v_text=T.fixture_text("v") + appended)
    assert pair_problems(w) == []


# ------------------------------------------------------------------------------------------------ X differs from the shipped entry
@pytest.mark.parametrize("old,new", [
    ("    tq4_attention: m72_exact", "    tq4_attention: m72_v1"),            # shipped is V's mode
    ("    kv_bits: 4  # C81", "    kv_bits: 8  # C81"),                         # a KV key
    ("    prefill_step_size: 512", "    prefill_step_size: 1024"),               # a non-KV key (the shipped entry IS X: every key)
], ids=["tq4-mode", "kv-bits", "non-kv-key"])
def test_new_x_that_differs_from_the_shipped_entry_refuses(tmp_path, old, new):
    """[NEW] (the baseline cannot see main) the shipped entry changes in one key: X no longer equals it; naming the shipped entry."""
    shipped = T.shipped_text()
    if "prefill_step_size: 512" in old:
        i = shipped.index(f"- name: {ENTRY}")
        shipped = shipped[:i] + shipped[i:].replace(old, new, 1)
    else:
        shipped = mutated(shipped, old, new)
    w = T.Stage4Repo(tmp_path, shipped=shipped)
    problems = pair_problems(w)
    assert problems and any("shipped" in p for p in problems), problems
    assert any("shipped" in p for p in arm_problems(w, "x"))


def test_new_a_shipped_main_without_the_entry_refuses(tmp_path):
    w = T.Stage4Repo(tmp_path, shipped="models: {}\n")
    assert any("shipped" in p for p in pair_problems(w))


# ------------------------------------------------------------------------------------------------ V differs from X beyond tq4_attention
@pytest.mark.parametrize("old,new", [
    ("    kv_bits: 4", "    kv_bits: 6"),
    ("    prefill_step_size: 512", "    prefill_step_size: 1024"),
    ("    mtp_verify_scan: joint_v1", "    mtp_verify_scan: per_query"),
], ids=["kv-bits", "non-kv-key", "mtp-key"])
def test_new_a_v_that_differs_from_x_beyond_tq4_attention_refuses(tmp_path, old, new):
    """[NEW] V = X + `tq4_attention: m72_v1` and nothing else: any other key (a KV key included) refuses, and says so."""
    v = T.fixture_text("v")
    i = v.index(f"- name: {ENTRY}")
    assert old in v[i:], old
    w = T.Stage4Repo(tmp_path, v_text=v[:i] + v[i:].replace(old, new, 1))
    problems = pair_problems(w)
    assert problems and any("tq4_attention" in p or "differs" in p for p in problems), problems
    assert arm_problems(w, "v")


def test_new_a_v_with_x_s_mode_refuses(tmp_path):
    """[NEW] V with `m72_exact` (= X, no treatment) refuses."""
    w = T.Stage4Repo(tmp_path, v_text=T.fixture_text("x").replace("# PROVISIONAL M76 arm X", "# PROVISIONAL M76 arm V"))
    assert pair_problems(w)


# ------------------------------------------------------------------------------------------------ N16 is the base commit itself
def test_new_n16_that_is_not_the_base_commit_refuses(tmp_path):
    """[NEW] the Wave 1 record names the base; a CORRECTLY NAMED N16 worktree (`m76-st4-n16`) at another commit (main itself, or the
    X arm's) refuses on the base rule alone — no problem is about worktree naming."""
    w = T.Stage4Repo(tmp_path)
    record = {f"stack_head_{a}": c for a, c in w.heads.items()}
    for i, commit in enumerate((w.m, w.x)):
        for arm in ("x", "v"):                                 # the sibling arm worktrees the adapter looks for beside the N16 root
            T.clone_at(w.repo, tmp_path / f"alt{i}" / f"m76-st4-{arm}", w.heads[arm])
        other = T.clone_at(w.repo, tmp_path / f"alt{i}" / "m76-st4-n16", commit)
        problems = PL.kv_arm_commit_problems(record, "n16", other, ENTRY, stage=4, main_root=w.main)
        assert problems and any("base" in p for p in problems), (commit, problems)
        assert not any("worktree is" in p or "m76-st4" in p for p in problems), problems
    assert PL.kv_arm_commit_problems(record, "n16", w.roots["n16"], ENTRY, stage=4, main_root=w.main) == []


def test_new_x_and_v_must_be_siblings_on_the_recorded_base(tmp_path):
    """[NEW] X and V are one commit each on the base: with a record naming another base, both refuse."""
    w = T.Stage4Repo(tmp_path)
    record = {"stack_head_n16": w.m}                                  # the shipped main commit is not the N16 base
    for arm in ("x", "v"):
        assert PL.kv_arm_commit_problems(record, arm, w.roots[arm], ENTRY, stage=4, main_root=w.main), arm


def test_new_a_base_that_is_not_main_with_only_the_kv_edit_refuses(tmp_path):
    """[NEW] the base is main with only this entry's `kv_bits` 0 / `tq4_attention` removed: a base carrying another change (X and V
    built consistently on it, so the baseline's pair check passes) refuses."""
    n16 = T.fixture_text("n16")
    i = n16.index(f"- name: {ENTRY}")
    tweak = lambda t: t[:i] + t[i:].replace("    prefill_step_size: 512", "    prefill_step_size: 1024", 1)       # noqa: E731
    w = T.Stage4Repo(tmp_path, base_text=tweak(n16), x_text=tweak(T.fixture_text("x")), v_text=tweak(T.fixture_text("v")))
    assert PL.kv_pair_commit_problems(w.roots["x"], w.roots["v"], PAIR, ENTRY) == []        # [INV] the baseline accepts this pair
    problems = pair_problems(w)
    assert problems and any("base" in p for p in problems), problems


def test_new_a_base_that_touches_a_comment_refuses(tmp_path):
    """[NEW] 'comments untouched' (spec constraint 1; amended from "passes", delivery 3): a base that adds a comment relative to main
    refuses, though the parsed entry is unchanged (the arms carry it consistently, so only the base rule can refuse)."""
    c = "\n# a trailing comment the base adds\n"
    w = T.Stage4Repo(tmp_path, base_text=T.fixture_text("n16") + c, x_text=T.fixture_text("x") + c, v_text=T.fixture_text("v") + c)
    assert PL.kv_pair_commit_problems(w.roots["x"], w.roots["v"], PAIR, ENTRY) == []        # [INV] the stage-3 pair rule accepts it
    problems = pair_problems(w)
    assert problems and any("base" in p for p in problems), problems


# ------------------------------------------------------------------------------------------------ the records
def wave1_record(**over):
    rec = kv_record(("n16", "x", "v"), build="s4", stage=4, **{k: PL.EXPECTED_BUILDS["s4"][k] for k in ("mlx_vlm", "mlx_serve", "production_ref")})
    rec.update(over)
    return rec


def test_new_the_stage4_wave1_record_holds_three_arms(tmp_path):
    """[NEW] `n16`, `x`, `v`, stamped `stage: 4`, on build s4: accepted; two arms, a missing stamp, stamp 3, another build refuse."""
    assert PL.kv_record_problems(wave1_record(), "s4", ("x", "v"), stage=4) == []
    assert PL.kv_record_problems(wave1_record(arms=["n16", "x"]), "s4", ("x", "v"), stage=4)
    assert PL.kv_record_problems(wave1_record(arms=["x", "v"]), "s4", ("x", "v"), stage=4)
    rec = wave1_record()
    del rec["stage"]
    assert PL.kv_record_problems(rec, "s4", ("x", "v"), stage=4)
    assert PL.kv_record_problems(wave1_record(stage=3), "s4", ("x", "v"), stage=4)
    assert PL.kv_record_problems(wave1_record(build="s3"), "s4", ("x", "v"), stage=4)


def test_new_a_stage3_record_is_refused_by_stage4_and_the_reverse():
    """[NEW] the stage binding of the Wave 1 record at `kv_record_problems`: a record without `stage` is stage 3's."""
    s3 = kv_record(("n16", "x", "v"))
    assert PL.kv_record_problems(s3, "s3", ("x", "v"), stage=3) == PL.kv_record_problems(s3, "s3", ("x", "v"))
    assert PL.kv_record_problems(s3, "s4", ("x", "v"), stage=4)
    assert PL.kv_record_problems(dict(s3, stage=4), "s3", ("x", "v"), stage=3)


COMMITS = {"x": "1" * 40, "v": "2" * 40}


def v8(**over):
    doc = dict(kind=fz.KIND_V8, lever="kv", stage=4, arms=["x", "v"], build="s4", x_commit=COMMITS["x"], v_commit=COMMITS["v"])
    doc.update(over)
    return doc


def w1_record(**over):
    doc = dict(wave1_record(), stack_head_x=COMMITS["x"], stack_head_v=COMMITS["v"])
    doc.update(over)
    return doc


def test_new_the_tg1_v8_must_name_the_wave1_records_commits():
    """[NEW] pair-shaped (x, v) v8 naming the same x / v commits as the Wave 1 record: accepted; a different x, a different v, a
    wrong pair shape, a stage-3 v8 or a stage-3 Wave 1 record: refused."""
    assert fz.stage4_v8_problems(v8(), w1_record()) == []
    assert fz.stage4_v8_problems(v8(x_commit="3" * 40), w1_record())
    assert fz.stage4_v8_problems(v8(v_commit="3" * 40), w1_record())
    assert fz.stage4_v8_problems(v8(arms=["n16", "x"]), w1_record())
    stage3 = v8()
    del stage3["stage"]
    assert fz.stage4_v8_problems(stage3, w1_record())
    stale = w1_record()
    del stale["stage"]
    assert fz.stage4_v8_problems(v8(), stale)
