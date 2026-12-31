"""Scope 3 (slice rule + the explicit worker flag) and the arm-run facts that feed it.

`run` (hermetic child, real git arms): the NEW arm runs with `--cache-session-shrink off` explicit, OLD with `on`; an omitted flag or a
flag that disagrees with the arm's own registry refuses (rc 2) at entry, in both phases. `compare`: admits a runtime-slice difference
ONLY on `cache_session_shrink`, ONLY `on` (OLD) -> `off` (NEW), in both phases at entry AND exit; every other slice key present and
equal; anything else rc 2. The reversed / mutated arm files are the healthy pair's records edited at one point.

Classes: [run] the arm's recorded facts; [flag] worker argv; [admit] rc 0; [refuse] rc 2.
"""
import copy

import pytest

from bench.tests.s35_shrink_off import adapter as A

OTHER_KEYS = ["draft_kind", "tq4_attention", "attention_policy", "mtp_verify_scan", "lazy_prompt_embeddings", "apc_enabled"]
SLOTS = [(ph, w) for ph in ("max1", "max2") for w in ("entry", "exit")]


def _flag(argv, name):
    i = argv.index(name)
    return argv[i + 1]


# ------------------------------------------------------------------------------------------------------- the arms' recorded facts
def test_run_records_each_arm_with_its_own_explicit_shrink_flag_and_slice(healthy):
    """[run] OLD: worker argv `--cache-session-shrink on`, slice `on`; NEW: `off` / `off`; both phases, entry and exit."""
    for arm, want in (("old", "on"), ("new", "off")):
        rec = healthy.record(arm)
        for ph, w in SLOTS:
            assert A.slice_of(rec, ph, w)["cache_session_shrink"] == want, (arm, ph, w)
            assert _flag(A.phase_of(rec, ph)[w]["worker"]["argv"], "--cache-session-shrink") == want, (arm, ph, w)


def test_run_every_other_slice_key_is_equal_between_the_arms(healthy):
    """[run] the arms differ in `cache_session_shrink` and nothing else in the slice (the premise of the slice rule)."""
    o, n = healthy.record("old"), healthy.record("new")
    for ph, w in SLOTS:
        so, sn = dict(A.slice_of(o, ph, w)), dict(A.slice_of(n, ph, w))
        so.pop("cache_session_shrink")
        sn.pop("cache_session_shrink")
        assert so == sn and len(so) >= 6, (ph, w, so, sn)


def test_run_both_arms_are_the_same_forks_and_new_is_a_child_of_old(healthy):
    """[run] the pins in the records: equal fork gitlinks, NEW's head a single-parent child of OLD's."""
    o, n = healthy.record("old")["pins"], healthy.record("new")["pins"]
    assert o["submodules"] == n["submodules"], "the two arms must be on the same forks"
    assert n["parents"] == [o["head"]]


@pytest.mark.parametrize("phase", ["max1", "max2"])
@pytest.mark.parametrize("arm", ["old", "new"])
def test_flag_an_omitted_shrink_flag_refuses_on_either_arm(healthy, make_world, work, arm, phase):
    """[flag] spec scope 3: 'an omitted flag refuses' (the fork's CLI default would come from MLX_VLM_SESSION_SHRINK_ON_RETIRE) --
    including the omission that happens to equal the registry's value (NEW: off)."""
    w = make_world(healthy.tree, arm)
    w.set_argv(drop=("--cache-session-shrink",))
    out = work / "o.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, phase)
    assert r.rc == 2 and not out.exists(), r.out[-1500:]
    assert "shrink" in r.out.lower()


@pytest.mark.parametrize("phase", ["max1", "max2"])
@pytest.mark.parametrize("arm,wrong", [("old", "off"), ("new", "on")])
def test_flag_a_flag_that_disagrees_with_the_arms_registry_refuses(healthy, make_world, work, arm, wrong, phase):
    """[flag] the worker's flag is checked against the arm's OWN registry value."""
    w = make_world(healthy.tree, arm)
    w.set_argv(replace={"--cache-session-shrink": wrong})
    out = work / "o.json"
    r = A.run_phase(w, A.S34_REQUESTS, out, phase)
    assert r.rc == 2 and not out.exists(), r.out[-1500:]


# ------------------------------------------------------------------------------------------------------- compare: admit / refuse
def test_admit_on_to_off_in_both_phases_entry_and_exit_is_the_only_admitted_difference(healthy):
    """[admit] OLD on -> NEW off everywhere, everything else equal: rc 0."""
    r = A.compare(healthy.out["old"], healthy.out["new"])
    assert r.rc == 0, r.out[-1500:]


def test_refuse_the_reversed_direction(healthy):
    """[refuse] spec boundary '`on -> off` reversed': NEW passed as OLD."""
    r = A.compare(healthy.out["new"], healthy.out["old"])
    assert r.rc == 2 and "usage:" not in r.out, r.out[-1500:]


@pytest.mark.parametrize("arm", ["old", "new"])
def test_refuse_an_arm_compared_with_itself(healthy, arm):
    """[refuse] no difference at all is not a one-field arm pair (nothing is certified by comparing an arm with itself)."""
    r = A.compare(healthy.out[arm], healthy.out[arm])
    assert r.rc == 2, r.out[-1500:]


@pytest.mark.parametrize("phase", ["max1", "max2"])
@pytest.mark.parametrize("key", OTHER_KEYS)
def test_refuse_a_slice_difference_on_a_second_key(mutable, key, phase):
    """[refuse] 'only on cache_session_shrink': a second differing key, entry slice of one phase, refuses (every key of the slice)."""
    old, new, write = mutable()
    cur = A.slice_of(new, phase, "entry")[key]
    A.slice_of(new, phase, "entry")[key] = "other" if cur != "other" else "other2"
    r = A.compare(*write(old, new))
    assert r.rc == 2, r.out[-1500:]


@pytest.mark.parametrize("phase,where", SLOTS)
def test_refuse_a_second_key_difference_at_exit_too(mutable, phase, where):
    """[refuse] the rule holds at entry AND exit of each phase."""
    old, new, write = mutable()
    A.slice_of(new, phase, where)["draft_kind"] = "off"
    assert A.compare(*write(old, new)).rc == 2


@pytest.mark.parametrize("phase,where", SLOTS)
def test_refuse_when_new_equals_old_in_one_slot(mutable, phase, where):
    """[refuse] 'in both phases, entry and exit': NEW reads `on` in one of the four slots (the difference is not in all)."""
    old, new, write = mutable()
    A.slice_of(new, phase, where)["cache_session_shrink"] = "on"
    r = A.compare(*write(old, new))
    assert r.rc == 2, r.out[-1500:]


@pytest.mark.parametrize("phase,where", SLOTS)
def test_refuse_when_old_reads_off_in_one_slot(mutable, phase, where):
    """[refuse] OLD must read `on` in all four slots."""
    old, new, write = mutable()
    A.slice_of(old, phase, where)["cache_session_shrink"] = "off"
    assert A.compare(*write(old, new)).rc == 2


@pytest.mark.parametrize("value", ["maybe", None, True, "ON", "On"])
def test_refuse_an_unrecognised_shrink_value(mutable, value):
    """[refuse] only the two recorded words `on` / `off` are admitted; anything else in NEW's slot refuses."""
    old, new, write = mutable()
    A.slice_of(new, "max1", "entry")["cache_session_shrink"] = value
    assert A.compare(*write(old, new)).rc == 2


@pytest.mark.parametrize("who", ["old", "new"])
def test_refuse_a_slice_key_missing_on_one_arm(mutable, who):
    """[refuse] 'every other slice key present and equal': a key absent on one side."""
    old, new, write = mutable()
    del A.slice_of({"old": old, "new": new}[who], "max2", "entry")["apc_enabled"]
    assert A.compare(*write(old, new)).rc == 2


def test_refuse_a_slice_key_missing_on_both_arms(mutable):
    """[refuse] absent on both sides is not 'present and equal'."""
    old, new, write = mutable()
    for rec in (old, new):
        del A.slice_of(rec, "max1", "exit")["mtp_verify_scan"]
    assert A.compare(*write(old, new)).rc == 2


def test_refuse_new_without_the_shrink_key(mutable):
    """[refuse] NEW's slice lacks `cache_session_shrink` altogether (not `off`)."""
    old, new, write = mutable()
    del A.slice_of(new, "max2", "exit")["cache_session_shrink"]
    assert A.compare(*write(old, new)).rc == 2


def test_the_mutation_harness_is_neutral_without_a_mutation(mutable):
    """[control] the helper used by the refusals above, writing the records unchanged, still compares rc 0."""
    old, new, write = mutable()
    assert A.compare(*write(copy.deepcopy(old), copy.deepcopy(new))).rc == 0
