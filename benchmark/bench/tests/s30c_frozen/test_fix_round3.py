"""S30 / C397 — fifth delivery: fix round 3. B8 A1-A7 (`load_attempt`) and the KV loader (`_kv_load_attempt`) read a tg1-p426 leg that
holds `<slot>.accounting.json` / `<slot>.harness_dnf.json` sidecars, checked the way the A8 loader checks them (sealed, equal to
chain.json's record, list entry and sidecar both or neither, no orphan). Legs (all on disk, the layout the loaders read):

  plain_accounting      a plain leg whose item `a` is an accounting-fault row (its sidecar stands for it)
  plain_hdnf            a plain leg whose item `b` ended `harness_fault_dnf` (two pre-outcome faults, no row)
  promoted_accounting   the discard-then-promote leg whose promoted rerun of `b` also carries the accounting marking (finding 3)
  discard_hdnf          the discard route's terminal state: `b` discarded twice -> `harness_fault_dnf`, its candidate rows on disk

Class of each test in the comment above it: (a) reproduces a failure the fix round repairs, (b) preserves an invariant.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bench import chain_rows as cr
from bench import p426_hooks as ph
from bench import p426_verify as V
from bench.tests import test_p371_chain_rows as RW
from bench.tests.s30c_frozen import support as S
from bench.tests.s30c_frozen import test_fix_round2 as R2
from bench.tests.s30c_frozen.test_fix_round2 import ATTEMPT, WAVE_DIR, plain_row, seeded


class AttemptReader(R2.AttemptReader):
    def try_read_bytes(self, path):
        """None when the file is absent, else the bytes (the real reader's contract)."""
        path = Path(path)
        return self.read_bytes(path, path.name) if path.is_file() else None

LEGS = ("plain_accounting", "plain_hdnf", "promoted_accounting", "discard_hdnf")


def sealed_item(root, slot, rindex=0, **extra):
    body = dict(slot=slot, verdict="reconciled", case="completed", problems=[])
    body.update(extra)
    return ph.write_exclusive(Path(root) / ph.ITEMS_DIR / ph.record_name(slot, rindex, "json"), body)


def hdnf_record(slot, invocation, reason="hook infrastructure error: x"):
    return ph.seal(dict(slot=slot, kind="harness_fault_dnf", reason=reason, stage="ready", rerun_index=1, invocation=invocation,
                        strict_fail=True, at="2026-11-26T00:00:00Z"))


def fault(ch, item, rindex, stage="ready"):
    ch.attempt(item, rindex, "harness_fault", reason="hook infrastructure error: x", stage=stage)


def make_leg(tmp_path, kind):
    results = tmp_path / "results"
    ch = RW.Chain(tmp_path)
    ch.root = results / WAVE_DIR / ATTEMPT
    ch.doc["p426"] = True
    root = ch.root
    slot_a, slot_b = RW.slot("a"), RW.slot("b")
    ledger, accounting, hdnf = [], [], []
    if kind == "plain_accounting":
        row_a = plain_row("a")
        inv = ch.inv(["a", "b"], rows=[row_a, plain_row("b")], attempt=1)
        item_a = sealed_item(root, slot_a)
        sealed_item(root, slot_b)
        ph.write_accounting(root, slot_a, 0, row_a, item_a, ["pairing"])
        accounting.append(dict(slot=slot_a, rerun_index=0, sidecar=f"items/{ph.record_name(slot_a, 0, 'accounting.json')}"))
        ledger = [dict(slot=slot_a, kind="row", invocation=inv["file"]), dict(slot=slot_b, kind="row", invocation=inv["file"])]
    elif kind == "plain_hdnf":
        inv = ch.inv(["a"], rows=[plain_row("a")], attempt=1, status="hook_stopped", expected=["a", "b"],
                     hook_stop=dict(before_slot=slot_b))
        fault(ch, "b", 0)
        fault(ch, "b", 1)
        sealed_item(root, slot_a)
        rec = hdnf_record(slot_b, inv["file"])
        hdnf.append(rec)
        ph.write_exclusive(root / ph.ITEMS_DIR / f"{cr.slot_file(slot_b)}.harness_dnf.json", rec)
        ledger = [dict(slot=slot_a, kind="row", invocation=inv["file"]), dict(slot=slot_b, kind="dnf", invocation=inv["file"])]
    elif kind == "promoted_accounting":
        inv1 = ch.inv(["a", "b"], rows=[plain_row("a"), seeded(S.candidate_row("b"))], attempt=1)
        ch.attempt("b", 0, "harness_fault", reason="tool_call_runaway candidate not proven: x", stage=cr.RUNAWAY_STAGE)
        raw_b = seeded(S.candidate_row("b"))
        inv2 = ch.inv(["b"], rows=[raw_b], attempt=2, phase="rerun", rerun_index=1)
        sealed_item(root, slot_a)
        sealed_item(root, slot_b, 0, verdict="invalid", case="tool_call_runaway_unproven", problems=["runaway_proof"])
        rec = ph.write_exclusive(root / ph.ITEMS_DIR / ph.record_name(slot_b, 1, "json"),
                                 dict(slot=slot_b, verdict="invalid", case="tool_call_runaway", fault_class="accounting",
                                      problems=["pairing"], checks=dict(runaway_proof=dict(ok=True), pairing=dict(ok=False)),
                                      tool_call_runaway=dict(S.FACTS, interval_source="fork default")))
        ch.attempt("b", 1, "accepted", accounting_fault=True, tool_call_runaway=dict(S.FACTS, item_record_sha256=rec["sha256"]))
        ph.write_accounting(root, slot_b, 1, raw_b, rec, ["pairing"])           # the hook writes it from the PROBE's row
        accounting.append(dict(slot=slot_b, rerun_index=1, sidecar=f"items/{ph.record_name(slot_b, 1, 'accounting.json')}"))
        ledger = [dict(slot=slot_a, kind="row", invocation=inv1["file"]),
                  dict(slot=slot_b, kind="row", rerun_index=1, invocation=inv2["file"], accounting_fault=True)]
    elif kind == "discard_hdnf":
        inv1 = ch.inv(["a", "b"], rows=[plain_row("a"), seeded(S.candidate_row("b"))], attempt=1)
        ch.attempt("b", 0, "harness_fault", reason="tool_call_runaway candidate not proven: x", stage=cr.RUNAWAY_STAGE)
        inv2 = ch.inv(["b"], rows=[seeded(S.candidate_row("b"))], attempt=2, phase="rerun", rerun_index=1)
        ch.attempt("b", 1, "harness_fault", reason="tool_call_runaway candidate not proven: y", stage=cr.RUNAWAY_STAGE)
        sealed_item(root, slot_a)
        sealed_item(root, slot_b, 0, verdict="invalid", case="tool_call_runaway_unproven", problems=["runaway_proof"])
        sealed_item(root, slot_b, 1, verdict="invalid", case="tool_call_runaway_unproven", problems=["runaway_proof"])
        rec = hdnf_record(slot_b, inv2["file"], reason="tool_call_runaway candidate not proven: y")
        hdnf.append(rec)
        ph.write_exclusive(root / ph.ITEMS_DIR / f"{cr.slot_file(slot_b)}.harness_dnf.json", rec)
        ledger = [dict(slot=slot_a, kind="row", invocation=inv1["file"]), dict(slot=slot_b, kind="dnf", invocation=inv2["file"])]
    ch.doc["p426_ledger"] = ledger
    ch.doc["p426_accounting_faults"] = accounting
    ch.doc["p426_harness_dnf"] = hdnf
    (root / "chain.json").write_text(json.dumps(ch.doc))
    (root / "leg.json").write_text(json.dumps(dict(session="s1")))
    (root / "HARVEST.json").write_text(json.dumps(dict(files=[])))
    (root / "schedule.json").write_text(json.dumps(dict(blocks=[dict(legs=[dict(lang="python", invocations=[
        dict(names=["a", "b"])])])])))
    return results, root


LOADERS = dict(
    load_attempt=lambda results: V.load_attempt(AttemptReader(results), ATTEMPT, "s1", "w"),
    kv_load_attempt=lambda results: V._kv_load_attempt(AttemptReader(results), ATTEMPT, "s1", "w"))


def read(tmp_path, kind, loader):
    results, root = make_leg(tmp_path, kind)
    return root, LOADERS[loader](results)


# ------------------------------------------------------------------------------------------------ reading the legs
# (a) a plain leg whose item `a` is an accounting-fault row: read; the row stands without a refusal, the attempt names the
# accounting fault (the attempt's `accounting` key: {id: {rerun_index, failed_checks}}).
@pytest.mark.parametrize("loader", sorted(LOADERS))
def test_a_plain_leg_with_an_accounting_sidecar_is_read(tmp_path, loader):
    root, att = read(tmp_path, "plain_accounting", loader)
    assert sorted(att["rows"]) == ["python/a", "python/b"] and att["dnf"] == {}
    assert att["accounting"] == {"python/a": dict(rerun_index=0, failed_checks=["pairing"])}
    assert att["harness_dnf"] == []


# (a) a plain leg whose item `b` ended `harness_fault_dnf`: read; b is a planned DNF slot marked as a harness DNF.
@pytest.mark.parametrize("loader", sorted(LOADERS))
def test_a_plain_leg_with_a_harness_dnf_sidecar_is_read(tmp_path, loader):
    root, att = read(tmp_path, "plain_hdnf", loader)
    assert sorted(att["rows"]) == ["python/a"] and sorted(att["dnf"]) == ["python/b"]
    assert att["dnf"]["python/b"]["harness_dnf"] is True and att["harness_dnf"] == ["python/b"]
    assert att["planned"] == 2 and att["accounting"] == {}


# (a) the discard route's terminal state: a candidate discarded twice -> `harness_fault_dnf`, its candidate rows still on disk.
@pytest.mark.parametrize("loader", sorted(LOADERS))
def test_a_discard_route_leg_ending_in_a_harness_fault_dnf_is_read(tmp_path, loader):
    root, att = read(tmp_path, "discard_hdnf", loader)
    assert sorted(att["rows"]) == ["python/a"], "the discarded candidate rows are not scored rows"
    assert att["dnf"]["python/b"]["harness_dnf"] is True and att["harness_dnf"] == ["python/b"] and att["planned"] == 2
    assert all(r.get("nonconv_kind") != S.KIND for r in att["rows"].values())


# (a) finding 3's leg: a promoted runaway that also carries the accounting marking (the hook wrote the sidecar from the probe's
# row, as `P426Hooks.after_attempt` does): read as the promoted row with the accounting fault named.
@pytest.mark.parametrize("loader", sorted(LOADERS))
def test_a_promoted_runaway_with_an_accounting_sidecar_is_read(tmp_path, loader):
    root, att = read(tmp_path, "promoted_accounting", loader)
    b = att["rows"]["python/b"]
    assert b["nonconv_kind"] == S.KIND and b["converged"] is False and b[S.KIND]["max_tokens"] == S.M_REAL
    assert att["accounting"] == {"python/b": dict(rerun_index=1, failed_checks=["pairing"])}


# ------------------------------------------------------------------------------------------------ refusals
def side(root, name):
    return root / "items" / name


def tamper_json(path, **changes):
    doc = json.loads(path.read_text())
    doc.update(changes)
    path.write_text(json.dumps(doc))               # not re-sealed: its sha256 no longer verifies


def stray_file(root, leg):
    (root / "items" / "stray.json").write_text(json.dumps(dict(slot=RW.slot("zzz"), verdict="reconciled")))


def orphan_accounting(root, leg):
    """An accounting sidecar no `p426_accounting_faults` entry stands behind (item b is a plain row)."""
    slot_b = RW.slot("b")
    ph.write_accounting(root, slot_b, 0, plain_row("b"), None, ["pairing"])


def tampered_hdnf(root, leg):
    tamper_json(side(root, f"{cr.slot_file(RW.slot('b'))}.harness_dnf.json"), reason="edited")


def stray_hdnf(root, leg):
    """A sealed harness-DNF sidecar for item a, which is no harness-DNF slot."""
    slot_a = RW.slot("a")
    ph.write_exclusive(side(root, f"{cr.slot_file(slot_a)}.harness_dnf.json"), hdnf_record(slot_a, "x.jsonl"))


def tampered_accounting(root, leg):
    item = "a" if leg == "plain_accounting" else "b"
    k = 0 if item == "a" else 1
    tamper_json(side(root, ph.record_name(RW.slot(item), k, "accounting.json")), failed_checks=["edited"])


REFUSALS = [
    # (name, leg, mutation, message fragment of ITS reason)
    ("stray_file", "plain_accounting", stray_file, None),
    ("stray_file", "plain_hdnf", stray_file, None),
    ("stray_file", "discard_hdnf", stray_file, None),
    ("orphan_accounting", "plain_accounting", orphan_accounting, "accounting record is incomplete|no accounting-fault row"),
    ("orphan_accounting", "plain_hdnf", orphan_accounting, "accounting record is incomplete|no accounting-fault row"),
    ("tampered_hdnf", "plain_hdnf", tampered_hdnf, "harness DNF sidecar is missing, unsealed or not chain.json's record"),
    ("tampered_hdnf", "discard_hdnf", tampered_hdnf, "harness DNF sidecar is missing, unsealed or not chain.json's record"),
    ("stray_hdnf", "plain_accounting", stray_hdnf, "harness DNF sidecar(s) of no harness-DNF slot"),
    ("stray_hdnf", "plain_hdnf", stray_hdnf, "harness DNF sidecar(s) of no harness-DNF slot"),
    ("tampered_accounting", "plain_accounting", tampered_accounting, "sidecar does not stand"),
]


# (a)/(b) a stray, orphan or tampered sidecar refuses, each for its own reason (the leg without the mutation reads, above).
@pytest.mark.parametrize("loader", sorted(LOADERS))
@pytest.mark.parametrize("name, leg, mutate, fragment", REFUSALS, ids=[f"{n}-{l}" for n, l, _m, _f in REFUSALS])
def test_a_stray_orphan_or_tampered_sidecar_refuses_for_its_own_reason(tmp_path, name, leg, mutate, fragment, loader):
    results, root = make_leg(tmp_path, leg)
    mutate(root, leg)
    with pytest.raises(V.RefusalError) as info:
        LOADERS[loader](results)
    if fragment:
        assert any(f in str(info.value) for f in fragment.split("|")), str(info.value)


# (b) a leg with neither sidecar kind and no `p426_harness_dnf` / `p426_accounting_faults` entry reads exactly as before.
@pytest.mark.parametrize("loader", sorted(LOADERS))
def test_a_leg_without_sidecars_reads_unchanged(tmp_path, loader):
    results, root = make_leg(tmp_path, "plain_accounting")
    for p in list((root / "items").glob("*.accounting.json")):
        p.unlink()
    doc = json.loads((root / "chain.json").read_text())
    doc.pop("p426_accounting_faults"), doc.pop("p426_harness_dnf"), doc.pop("p426_ledger")
    (root / "chain.json").write_text(json.dumps(doc))
    att = LOADERS[loader](results)
    assert sorted(att["rows"]) == ["python/a", "python/b"]
