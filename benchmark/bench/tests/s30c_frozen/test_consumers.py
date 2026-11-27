"""S30 / C397 — the consumers of non-converged kinds (criterion 4; spec 'Consumers of non-converged kinds that must name the new
kind'): the signals' per-attempt quality (`acc_strict@budget`, `nonconv_kinds`) and the runaway tax (`bench.p426_signals`).

The B8 / B8-A8 per-item-kinds reader the specification names could not be located on the baseline by kind name (the signals
read `nonconv_kind` generically); its test is therefore the signals' per-item kinds below, and the report says so.
Class of each test in the comment above it: (a) reproduces a failure the specification fixes, (b) preserves an invariant,
(c) new behaviour."""
from __future__ import annotations

import pytest

from bench import p426_signals as sig
from bench.tests.s30c_frozen import support as S


def row(passed, converged, kind=None, flags=()):
    return dict(passed=passed, converged=converged, nonconv_kind=kind, nonconv_flags=list(flags))


def att(rows, dnf=()):
    ids = sorted(rows)
    return dict(name="a1", rows=rows, planned_ids=ids, planned=len(ids), dnf=list(dnf), chain={})


RUNAWAY = row(False, False, S.KIND, [S.KIND])


# (a) the runaway tax names the kind: a `tool_call_runaway` row is counted in its own category and in the union.
def test_the_runaway_tax_counts_the_new_kind_and_its_union():
    tax = sig._tax(att({"python/a": row(True, True), "rust/react": RUNAWAY, "rust/b": row(False, False, "budget_hit", ["budget_hit"])}))
    assert tax["counts"][S.KIND] == 1                # the kind is present by key because an item has it
    assert S.KIND not in sig._tax(att({"python/a": row(True, True)}))["counts"]    # and absent otherwise (sheets stay identical) and tax["items"][S.KIND] == ["rust/react"]
    assert tax["counts"]["budget_hit"] == 1
    assert tax["union"] == 2 and sorted(tax["union_items"]) == ["rust/b", "rust/react"]


# (a) the tax reads the kind OR the flag (as it does for every category): a row with only the kind, only the flag.
@pytest.mark.parametrize("r", [row(False, False, S.KIND), row(False, False, None, [S.KIND])])
def test_the_tax_reads_the_kind_or_the_flag(r):
    assert sig._tax(att({"rust/react": r}))["counts"][S.KIND] == 1


# (b) the existing categories are counted exactly as before, and a clean row counts nowhere.
def test_the_existing_tax_categories_are_unchanged():
    rows = {"a": row(True, True), "b": row(False, False, "budget_hit", ["budget_hit"]),
            "c": row(False, False, "looping", ["looping"]), "d": row(False, False, "client_inactivity", ["client_inactivity"])}
    tax = sig._tax(att(rows))
    assert tax["counts"]["budget_hit"] == 1 and tax["counts"]["looping"] == 1 and tax["counts"]["client_inactivity"] == 1
    assert tax["union"] == 3 and sum(tax["counts"].values()) == 3
    assert tax["client_abort"].keys() == {"d"}


# (c) criterion 4: non-converged and a FAIL in acc_strict@budget, even when its final tree passes (graded on the final tree:
# `acc` lenient may credit the tree, the strict key never does).
@pytest.mark.parametrize("tree_passes", [False, True])
def test_a_runaway_row_is_a_strict_fail_whatever_its_final_tree_grades(tree_passes):
    rows = {"python/a": row(True, True), "rust/react": row(tree_passes, False, S.KIND, [S.KIND])}
    q = sig._arm_quality(att(rows))
    assert q["strict"] == 1 and q["acc_strict_at_budget"] == 0.5
    assert q["converged"] == 1 and q["conv_pct"] == 50.0
    assert q["lenient"] == (2 if tree_passes else 1)
    assert q["nonconv_kinds"] == {S.KIND: 1}


# (c) by kind in the per-item kinds, and a scored row: it is not a transport DNF and does not inflate that count.
def test_a_runaway_row_is_listed_by_kind_and_is_not_a_transport_dnf():
    q = sig._arm_quality(att({"python/a": row(True, True), "rust/react": RUNAWAY}))
    assert q["transport_dnf"] == [] and "transport_dnf" not in q["nonconv_kinds"]
    q2 = sig._arm_quality(att({"python/a": row(True, True)}, dnf=["rust/react"]) | dict(planned_ids=["python/a", "rust/react"], planned=2))
    assert q2["transport_dnf"] == ["rust/react"] and q2["nonconv_kinds"] == {"transport_dnf": 1}


# (b) a runaway row sits in the planned ids like any scored row and never becomes a `dnf` entry in the chain's DNF table.
def test_a_runaway_row_is_not_in_the_dnf_table():
    a = att({"python/a": row(True, True), "rust/react": RUNAWAY})
    a["chain"] = {"p426_dnf": []}
    assert sig._dnf_table(a) == {}


# (b) the strict key is unchanged for the rows it already handled.
def test_the_strict_key_is_unchanged_for_existing_rows():
    rows = {"a": row(True, True), "b": row(True, False, "budget_hit", ["budget_hit"]), "c": row(False, True),
            "d": row(False, False, "looping", ["looping"])}
    q = sig._arm_quality(att(rows))
    assert q["strict"] == 1 and q["lenient"] == 2 and q["converged"] == 2
    assert q["nonconv_kinds"] == {"budget_hit": 1, "looping": 1}
