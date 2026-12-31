"""Part S, the witness itself (`bench.m87_s2_witness`; spec s45 v0.6) on the fork's tiny real worker: a tiny hybrid
Qwen 3.5 (gated delta + attention) through the real `ResponseGenerator`, `stream_generate` and stage 2 pool, over the
in-process ASGI app the fork's own tests use (`mlx_vlm/tests/test_native_retention_capacity.py`,
`test_m87s2_media.py`). Run in the fork's interpreter:

    PYTHONPATH=benchmark ../impl/.venv/bin/python -m pytest -q -p no:cacheprovider benchmark/bench/tests/test_m87_s2_witness_worker.py

Skipped, with the reason, where `mlx_vlm`, its stage 2 pool or those test helpers cannot be imported (the stack's own
interpreter). A clean script, the same script without the witness (the witness changes nothing), media, and one seeded
fault per check: a restore with one changed row, with the later recurrent state, with changed metadata, a missing
witness copy, another picture at equal token ids, a witness that changes an answer, a fault inside the witness."""
from __future__ import annotations

import functools
import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

# The fork whose interpreter runs this (`../impl/.venv/bin/python` → `../impl`): its venv's editable install may name
# another checkout, so its own tree goes first when it holds the pool.
FORK = Path(sys.prefix).parent
if (FORK / "mlx_vlm" / "apc_serial.py").is_file() and "mlx_vlm" not in sys.modules:
    sys.path.insert(0, str(FORK))

try:
    import mlx.core as mx
    from mlx_vlm import apc_serial as serial
    from mlx_vlm.generate import dispatch

    if not hasattr(getattr(serial, "SerialSlotPool", None), "retire_turn"):
        raise ImportError(f"{serial.__file__} has no stage 2 SerialSlotPool (put the fork on PYTHONPATH)")
    NRC = importlib.import_module("mlx_vlm.tests.test_native_retention_capacity")
    MED = importlib.import_module("mlx_vlm.tests.test_m87s2_media")
except ImportError as _e:  # the stack's interpreter, or a fork without stage 2
    pytest.skip(f"mlx_vlm with its stage 2 pool and test helpers is not importable here: {_e}",
                allow_module_level=True)

from bench import m87_s2_witness as WM  # noqa: E402

HOOK = Path(WM.__file__).resolve().parent / "m87s2_witness_hook"
SYSTEM = "Invoice. " + " ".join(f"word{i}" for i in range(10, 150))
OTHER = "Report. " + " ".join(f"word{i}" for i in range(150, 240))


@pytest.fixture
def entries(monkeypatch):
    seen = []
    monkeypatch.setattr(WM, "emit", seen.append)
    return seen


class Observe:
    """Per request: the generated tokens and the reused prefix; `cancel_at`: requests cancelled after two chunks."""

    def __init__(self, patch, cancel_at=()):
        api = importlib.import_module("mlx_vlm.generate")
        stream, self.requests, self.cancel_at = api.stream_generate, [], set(cancel_at)

        def observed(*args, **kwargs):
            entry = {"tokens": [], "cached": None}
            self.requests.append(entry)
            n = len(self.requests)
            if n in self.cancel_at and kwargs.get("_serial_cancelled") is not None:
                real = kwargs["_serial_cancelled"]
                kwargs["_serial_cancelled"] = lambda: len(entry["tokens"]) >= 2 or real()
            for chunk in stream(*args, **kwargs):
                if getattr(chunk, "finish_reason", None) is None:
                    entry["tokens"].append(int(chunk.token))
                entry["cached"] = int(getattr(chunk, "cached_tokens", 0) or 0)
                yield chunk
        patch.setattr(api, "stream_generate", observed)


def text_script(monkeypatch, *, witness=True, max_hot=1, before=None, turns=6):
    """X t1; Y t1 (X's system prompt: a copy); X t2 (X parked: from its compact copy, the replay's end); X t3 edits t2
    (X hot: a live cut to the anchor); C t1 cancelled mid-stream; C t2 (from what the cancel left)."""
    monkeypatch.setenv("MLX_VLM_APC_MAX_HOT", str(max_hot))
    monkeypatch.delenv("MLX_VLM_APC_MEMORY_LIMIT_GB", raising=False)
    out = {}
    with pytest.MonkeyPatch.context() as local:
        seen = Observe(local, cancel_at={5})
        if before is not None:
            before(local)
        if witness:
            WM.install()
        try:
            with NRC.worker(NRC.tokenizer(), NRC.tiny_model, True, False, 512) as (host, _):
                ask = MED._ask
                system, other = {"role": "system", "content": SYSTEM}, {"role": "system", "content": OTHER}
                x1 = [system, {"role": "user", "content": "Report. note"}]
                _, a1 = ask(x1, "X", thinking=False)
                steps = [lambda: ask([system, {"role": "user", "content": "Invoice. edit"}], "Y", thinking=False)]
                x2 = x1 + [{"role": "assistant", "content": a1}, {"role": "user", "content": "note"}]
                steps += [lambda: ask(x2, "X", thinking=False),
                          lambda: ask(x2[:-1] + [{"role": "user", "content": "edit note"}], "X", thinking=False)]
                c1 = [other, {"role": "user", "content": "Report. word9"}]
                steps += [lambda: ask(c1, "C", thinking=False, max_tokens=8),
                          lambda: ask(c1 + [{"role": "assistant", "content": "word7"},
                                            {"role": "user", "content": "note"}], "C", thinking=False)]
                for step in steps[: turns - 1]:
                    step()
                out["held"] = WM.W.held()
                if witness:
                    host.reset_serial_pool()
                    out["held_after_reset"] = WM.W.held()
        finally:
            if witness:
                WM.uninstall()
    out["requests"] = seen.requests
    return out


def checks(entries):
    return [e["check"] for e in entries if e.get("event") == "select" and e.get("check")]


@pytest.fixture(scope="module")
def reference():
    mp = pytest.MonkeyPatch()
    try:
        return text_script(mp, witness=False)
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def clean():
    mp, seen = pytest.MonkeyPatch(), []
    mp.setattr(WM, "emit", seen.append)
    try:
        return text_script(mp), seen
    finally:
        mp.undo()


# ------------------------------------------------------------------------------------------------- the clean script
def test_every_restore_has_an_equal_witness_row_and_the_ways_and_positives_occur(clean):
    out, seen = clean
    warm = [r["cached"] for r in out["requests"] if r["cached"]]
    rows = checks(seen)
    assert not [e["fault"] for e in seen if e.get("event") == "fault"], \
        sorted({e["fault"] for e in seen if e.get("event") == "fault"})
    assert len(warm) >= 4 and sorted(c["boundary"] for c in rows) == sorted(warm), (warm, rows)
    assert all(c["equal"] for c in rows), [c for c in rows if not c["equal"]]
    ways = {w for c in rows for w in c["ways"]}
    assert {"live", "live_cut", "apc", "copy", "after_replay", "after_cancel"} <= ways, ways
    fired = {k for c in rows for k, v in c["positives"].items() if v is True}
    assert fired == set(WM.POSITIVES), [c["positives"] for c in rows]
    for c in rows:
        assert c["verify_block"] == WM.VERIFY and c["steps"] == WM.STEPS and c["chunk_tokens"] >= 1
        assert c["max_logit_diff"] == 0.0 and isinstance(c["witness_s"], float)
    cut = [c for c in rows if "live_cut" in c["ways"]]
    assert cut and all(c["retained_before"] > c["boundary"] and c["rows_after_written_by"] for c in cut)
    assert any("anchor" in c["kinds"] for c in rows) and any("prompt_end" in c["kinds"] for c in rows)


def test_the_witness_changes_nothing(clean, reference):
    out, _ = clean
    assert [(r["cached"], r["tokens"]) for r in out["requests"]] == \
        [(r["cached"], r["tokens"]) for r in reference["requests"]]


def test_copies_are_freed_when_no_record_can_use_them(clean):
    out, seen = clean
    assert out["held"]["held_copies"] > 0 and out["held"]["held_bytes"] > 0
    assert out["held_after_reset"] == {"held_copies": 0, "held_bytes": 0}
    ends = [e for e in seen if e.get("event") == "end"]
    assert ends and all(isinstance(e["copy_bytes"], int) for e in ends)
    assert any(e["unfinished"] for e in ends)                     # the cancelled turn


# ------------------------------------------------------------------------------------------------- seeded faults
def _route_fault(name, change):
    """`_Route.<name>` hands a cache that `change` altered after the route built it."""
    def before(patch):
        real = getattr(serial._Route, name)

        def faulty(self, *a, **k):
            result = real(self, *a, **k)
            if isinstance(result, tuple) and result[0] is not None and result[1]:
                change(WM.W.harness(), result[0], result[1])
            return result
        patch.setattr(serial._Route, name, faulty)
    return before


def _fails(seen, field=None):
    bad = [c for c in checks(seen) if not c["equal"]]
    assert bad, checks(seen)
    if field:
        assert any(field in d["field"] or field in d["path"] for c in bad for d in c["state_diffs"]), bad
    return bad


def test_a_restore_with_one_changed_row_fails(monkeypatch, entries):
    text_script(monkeypatch, before=_route_fault("own", lambda H, cache, n: H.perturb_kv_row(cache, n - 1)), turns=4)
    _fails(entries, "keys")


def test_a_restore_with_changed_metadata_fails(monkeypatch, entries):
    text_script(monkeypatch, before=_route_fault("copy", lambda H, cache, n: H.perturb_metadata(cache)), turns=2)
    bad = _fails(entries)
    assert all(c["route"] == "copy" for c in bad)


def test_a_restore_with_the_later_recurrent_state_fails(monkeypatch, entries):
    def before(patch):
        H = WM.W.harness()
        patch.setattr(serial, "cut_layers", lambda layers, b, point, path="": H.cut(layers, b, None, keep_later=True))
    text_script(monkeypatch, before=before, turns=4)
    bad = _fails(entries)
    assert any(d["path"] for c in bad for d in c["state_diffs"] + c["continuation_diffs"])


def test_a_restore_whose_witness_copy_is_missing_fails(monkeypatch, entries):
    real = WM.Witness.take

    def before(patch):
        patch.setattr(WM.Witness, "take", lambda self, req, key, cache, how, segs: None if how == "prefill"
                      else real(self, req, key, cache, how, segs))
    text_script(monkeypatch, before=before, turns=2)
    bad = _fails(entries)
    assert all(c["missing"] for c in bad)


def test_a_witness_that_changes_an_answer_is_seen_by_the_comparison(monkeypatch, entries, reference):
    real = WM.Witness.check

    def before(patch):
        def touching(self, req, route, n, handed, source, kinds):
            row = real(self, req, route, n, handed, source, kinds)
            self.harness().perturb_kv_row(handed, n - 1)        # the seeded fault: the handed cache is touched
            return row
        patch.setattr(WM.Witness, "check", touching)
    out = text_script(monkeypatch, before=before)
    # the answers differ from the run without the witness: the verdict's twin comparison names it (VOID)
    assert [r["tokens"] for r in out["requests"]] != [r["tokens"] for r in reference["requests"]]


def test_a_fault_inside_the_witness_is_a_fault_entry_and_changes_no_answer(monkeypatch, entries, reference):
    def before(patch):
        patch.setattr(WM.Witness, "check", lambda self, *a: (_ for _ in ()).throw(KeyError("seeded")))
    out = text_script(monkeypatch, before=before)
    faults = [e for e in entries if e.get("event") == "fault"]
    assert faults and all("seeded" in e["fault"] for e in faults)
    assert [(r["cached"], r["tokens"]) for r in out["requests"]] == \
        [(r["cached"], r["tokens"]) for r in reference["requests"]]


# ------------------------------------------------------------------------------------------------------------ media
def media_script(monkeypatch, *, before=None):
    """A picture chat (thinking on) and its text turn; then the picture swapped for one of equal size at equal ids."""
    def script(host):
        m1 = MED._first("http://media.test/a")
        _, a1 = MED._ask(m1, "X")
        MED._ask(MED._next(m1, a1, "Invoice. word50 word51"), "X")
        MED._ask(MED._first("http://media.test/b"), "K")
    with pytest.MonkeyPatch.context() as local:
        if before is not None:
            before(local)
        WM.install()
        try:
            seen, _, _ = MED._serve(monkeypatch, script)
        finally:
            WM.uninstall()
    return seen.requests


def test_a_text_turn_after_a_picture_is_witnessed(monkeypatch, entries):
    reqs = media_script(monkeypatch)
    rows = checks(entries)
    assert reqs[1]["cached"] > 0 and rows and all(c["equal"] for c in rows), rows
    assert any("after_medium" in c["ways"] for c in rows)
    assert not [e for e in entries if e.get("event") == "fault"]


def test_another_picture_at_equal_token_ids_finds_no_witness(monkeypatch, entries):
    def before(patch):                     # the seeded fault: the pool's identity forgets the media
        real = serial.SerialSlotPool.identical_below
        patch.setattr(serial.SerialSlotPool, "identical_below",
                      lambda self, record, tokens, extra_hash, boundary, media=(): real(
                          self, record, tokens, extra_hash, boundary, record.media))
    reqs = media_script(monkeypatch, before=before)
    swapped = [c for c in checks(entries) if c["boundary"] == reqs[2]["cached"]]
    assert reqs[2]["cached"] > 0 and swapped, (reqs, checks(entries))
    assert all(not c["equal"] and c["missing"] and c["other_media_copies"] >= 1 for c in swapped), swapped


# --------------------------------------------------------------------------------------------- loading and its checks
def test_media_keys():
    a = {"positions": [5, 6, 7], "digest": "aaa"}
    assert WM.media_key(a, None, 5) == "none" and WM.media_key(a, None, 8) == "aaa"
    assert WM.media_key(a, None, 6) is None and WM.media_key(None, None, 3) is None
    assert WM.media_key({**a, "digest": "bbb"}, None, 8) != WM.media_key(a, None, 8)


def test_a_missing_function_or_another_signature_fails_loudly(monkeypatch):
    monkeypatch.setattr(serial.SerialSlotPool, "capture", lambda self, prompt_cache, boundary, kind: True)
    with pytest.raises(WM.WitnessError, match="capture"):
        WM.wrap_pool(serial)
    monkeypatch.delattr(serial.SerialSlotPool, "capture")
    with pytest.raises(WM.WitnessError, match="missing"):
        WM.wrap_pool(serial)
    monkeypatch.setattr(dispatch, "_prime_cached_prefix_rope_state", lambda m: True)
    with pytest.raises(WM.WitnessError, match="_prime_cached_prefix_rope_state"):
        WM.wrap_dispatch(dispatch)
    WM.uninstall()


def _python(tmp_path, script_name, code):
    script = tmp_path / script_name
    script.write_text(code)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = os.pathsep.join([str(HOOK), str(Path(serial.__file__).parents[1])])
    return subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=120)


def test_the_hook_does_nothing_outside_the_model_worker(tmp_path):
    r = _python(tmp_path, "mlx-serve", "import sys; print('m87_s2_witness' in sys.modules)")
    assert r.returncode == 0 and r.stdout.strip() == "False" and WM.PREFIX not in r.stderr, r.stderr[-500:]


def test_the_hook_arms_the_worker_and_wraps_the_pool_once_imported(tmp_path):
    code = ("import sys; assert 'mlx_vlm.apc_serial' not in sys.modules\n"
            "import importlib; d = importlib.import_module('mlx_vlm.generate.dispatch')\n"
            "s = importlib.import_module('mlx_vlm.apc_serial')\n"
            "print(hasattr(s.SerialSlotPool.select, '__wrapped__'), hasattr(d._prime_cached_prefix_rope_state, "
            "'__wrapped__'), hasattr(s.media_items, '__wrapped__'))\n")
    r = _python(tmp_path, "mlx_vlm.server", code)
    assert r.returncode == 0, r.stderr[-800:]
    assert r.stdout.split() == ["True", "True", "True"] and '"event": "armed"' in r.stderr


# ============================================================================ the checker's tests (fix round 1)
# Copied from the checker's `test_m87_s2_witness_check.py` (worker side); what they assert is kept.
def msg(role, text):
    return {"role": role, "content": text}


def scenario(monkeypatch, plan, *, witness=True, max_hot=1, before=None, cancel_at=()):
    """`plan(ask, system)` runs requests through the tiny real worker; returns the per-request observations."""
    monkeypatch.setenv("MLX_VLM_APC_MAX_HOT", str(max_hot))
    monkeypatch.delenv("MLX_VLM_APC_MEMORY_LIMIT_GB", raising=False)
    with pytest.MonkeyPatch.context() as local:
        seen = Observe(local, cancel_at=cancel_at)
        if before is not None:
            before(local)
        if witness:
            WM.install()
        try:
            with NRC.worker(NRC.tokenizer(), NRC.tiny_model, True, False, 512):
                plan(MED._ask, msg("system", SYSTEM))
        finally:
            if witness:
                WM.uninstall()
    return seen.requests


def two_chats_then_x2(ask, system):
    x1 = [system, msg("user", "Report. note")]
    _, a1 = ask(x1, "X", thinking=False)
    ask([system, msg("user", "Invoice. edit")], "Y", thinking=False)
    ask(x1 + [msg("assistant", a1), msg("user", "note")], "X", thinking=False)


def bad_rows(entries):
    return [c for c in checks(entries) if not c["equal"]]


def summary(entries):
    return [(c["route"], c["boundary"], c["equal"], c["ways"], c["copies_for_key"], c.get("copy_how"))
            for c in checks(entries)]


def damage_after(name, damage):
    """The pool's own `name` runs, then `damage(harness, record)` ruins the record it just stored."""
    def before(patch):
        real = getattr(serial.SerialSlotPool, name)

        def faulty(self, record, *a, **k):
            out = real(self, record, *a, **k)
            damage(WM.W.harness(), record)
            return out
        patch.setattr(serial.SerialSlotPool, name, faulty)
    return before


def test_control_the_script_is_clean(monkeypatch, entries):
    scenario(monkeypatch, two_chats_then_x2)
    rows = checks(entries)
    assert rows and not bad_rows(entries) and not [e for e in entries if e.get("event") == "fault"]


def test_a_row_damaged_while_the_pool_stores_the_turn_is_seen(monkeypatch, entries):
    """`_capture_retained` (called from `_store`, inside `end_request`) ruins one used KV row of the stored record:
    the retained end must have been copied before, so the restore differs from it."""
    before = damage_after("_capture_retained", lambda H, r: H.perturb_kv_row(r.layers, r.boundary - 1))
    scenario(monkeypatch, two_chats_then_x2, before=before)
    assert bad_rows(entries), summary(entries)


def cut_fault_inside(owner, name, when=lambda a, k: True):
    """`serial.cut_layers` keeps the later recurrent state, but only while `SerialSlotPool.<name>` runs."""
    state = {"in": False}

    def before(patch):
        H = WM.W.harness()
        real_cut, real = serial.cut_layers, getattr(owner, name)

        def cut(layers, b, point, path=""):
            return H.cut(layers, b, None, keep_later=True) if state["in"] else real_cut(layers, b, point, path=path)

        @functools.wraps(real)
        def inside(self, *a, **k):
            state["in"] = when(a, k)
            try:
                return real(self, *a, **k)
            finally:
                state["in"] = False
        patch.setattr(serial, "cut_layers", cut)
        patch.setattr(owner, name, inside)
    return before


def stored_ends(monkeypatch, plan, before, **kw):
    """The record each request left, observed (no witness): the control that a seeded fault changes the state."""
    seen = []

    def with_probe(patch):
        if before is not None:
            before(patch)
        real = serial.SerialSlotPool.end_request

        @functools.wraps(real)
        def end(self, completed):
            slot = getattr(getattr(self, "lease", None), "slot", None)
            out = real(self, completed)
            if slot is not None and slot.layers is not None:
                H = WM.W.harness()
                seen.append(H.observe(H.clone_cache(slot.layers, used_rows_only=True)))
            return out
        patch.setattr(serial.SerialSlotPool, "end_request", end)
    scenario(monkeypatch, plan, witness=False, before=with_probe, **kw)
    return seen


def test_a_later_recurrent_state_kept_by_the_retire_cut_is_seen(monkeypatch, entries):
    """`retire_turn` cuts the cache to the prompt end before the canonical replay; a cut that keeps the later recurrent
    state there must be seen (the cut is compared with the prompt-end copy)."""
    fault = cut_fault_inside(serial.SerialSlotPool, "retire_turn")
    clean, faulty = stored_ends(monkeypatch, two_chats_then_x2, None), stored_ends(monkeypatch, two_chats_then_x2, fault)
    H = WM.W.harness()
    assert H.content(H.compare(clean[0], faulty[0])), "control: the seeded fault must change the stored state"
    scenario(monkeypatch, two_chats_then_x2, before=fault)
    assert bad_rows(entries), summary(entries)


def cancelled_x2(ask, system):
    x1 = [system, msg("user", "Report. note")]
    _, a1 = ask(x1, "X", thinking=False)
    x2 = x1 + [msg("assistant", a1), msg("user", "note")]
    ask(x2, "X", thinking=False, max_tokens=8)               # request 2: cancelled after two tokens
    ask(x2 + [msg("assistant", "word7"), msg("user", "note")], "X", thinking=False)    # from what the cancel left


def test_a_cancel_cut_that_keeps_a_later_recurrent_state_is_seen(monkeypatch, entries):
    fault = cut_fault_inside(serial.SerialSlotPool, "end_request")      # only an unfinished turn cuts there
    clean = stored_ends(monkeypatch, cancelled_x2, None, cancel_at={2})
    faulty = stored_ends(monkeypatch, cancelled_x2, fault, cancel_at={2})
    H = WM.W.harness()
    assert len(clean) == len(faulty), (len(clean), len(faulty))
    assert any(H.content(H.compare(a, b)) for a, b in zip(clean, faulty)), "control: the fault is real"
    scenario(monkeypatch, cancelled_x2, before=fault, cancel_at={2})
    assert bad_rows(entries), summary(entries)


def test_a_restore_equal_to_a_damaged_second_copy_still_fails(monkeypatch, entries):
    """The key holds the good copy; a second, damaged copy of the same tokens is added and the handed state is that
    damaged state: the restore must fail."""
    def before(patch):
        real_check = WM.Witness.check

        def check(self, req, route, n, handed, source, kinds):
            H = self.harness()
            key = req.key(n)
            good = (self.copies.get(key) or [None])[-1]
            if good is not None:
                damaged = H.clone_cache(handed, used_rows_only=True)
                H.perturb_kv_row(damaged, n - 1)
                H.perturb_kv_row(handed, n - 1)                 # the pool hands the damaged state
                self.copies[key].append(WM.Copy([WM.to_host(x) for x in damaged], good.writer, "end", good.segments))
            return real_check(self, req, route, n, handed, source, kinds)
        patch.setattr(WM.Witness, "check", check)
    scenario(monkeypatch, two_chats_then_x2, before=before)
    assert checks(entries) and bad_rows(entries), summary(entries)


def test_the_check_leaves_the_handed_cache_as_it_was(monkeypatch, entries):
    seen = []

    def before(patch):
        real = WM.Witness.check

        def check(self, req, route, n, handed, source, kinds):
            H = self.harness()
            a = H.observe(H.clone_cache(handed, used_rows_only=True))
            row = real(self, req, route, n, handed, source, kinds)
            seen.append(H.content(H.compare(a, H.observe(H.clone_cache(handed, used_rows_only=True)))))
            return row
        patch.setattr(WM.Witness, "check", check)
    scenario(monkeypatch, two_chats_then_x2, before=before)
    assert seen and all(not d for d in seen)


def test_position_and_random_state_are_put_back():
    class Inner:
        pass

    class Lm:
        pass
    inner, lm = Inner(), Lm()
    lm.model = inner
    lm._rope_deltas, lm._position_ids = mx.array([3]), mx.array([[1, 2]])
    model = type("M", (), {})()
    model.language_model = lm
    mx.random.seed(7)
    before = [mx.array(k) for k in mx.random.state]
    saved = WM.save_state(model)
    lm._rope_deltas, lm._position_ids, lm._rope_new = mx.array([9]), mx.array([[8]]), 1
    mx.random.normal((3,))
    WM.restore_state(saved)
    assert int(lm._rope_deltas[0]) == 3 and lm._position_ids.tolist() == [[1, 2]] and not hasattr(lm, "_rope_new")
    assert all(bool(mx.array_equal(a, b)) for a, b in zip(before, mx.random.state))


def test_ways_of_the_clean_script_match_what_the_script_did(monkeypatch, entries):
    """X t1, Y t1, X t2: nothing was cancelled and no medium was read: neither way may be counted."""
    scenario(monkeypatch, two_chats_then_x2)
    ways = {w for c in checks(entries) for w in c["ways"]}
    assert "after_cancel" not in ways and "after_medium" not in ways, ways
    assert ways, ways


# ------------------------------------------------------------------- fix round 1: the ends a turn leaves, the cut
def symmetric(patch):
    """The worker renders symmetrically: a finished turn keeps its decode end (no retire, no replay)."""
    api = importlib.import_module("mlx_vlm.generate")
    inner = api.stream_generate
    patch.setattr(api, "stream_generate", lambda *a, **k: inner(*a, **{**k, "is_asymmetric_rendering": False}))


def both(*befores):
    def before(patch):
        for b in befores:
            b(patch)
    return before


def cuts(entries):
    return [e for e in entries if e.get("event") == "cut"]


def test_the_decode_end_is_restored_from_its_own_copy(monkeypatch, entries):           # control of the next test
    scenario(monkeypatch, two_chats_then_x2, before=symmetric)
    rows = checks(entries)
    assert any(c["copy_how"] == "end" for c in rows) and not bad_rows(entries), summary(entries)
    assert not cuts(entries)


def test_a_row_damaged_while_the_pool_stores_a_decode_end_is_seen(monkeypatch, entries):
    damage = damage_after("_capture_retained", lambda H, r: H.perturb_kv_row(r.layers, r.boundary - 1))
    scenario(monkeypatch, two_chats_then_x2, before=both(symmetric, damage))
    bad = bad_rows(entries)
    assert any(c["copy_how"] == "end" and not c.get("missing") and not c["equal_state"] for c in bad), summary(entries)


def test_the_retire_cuts_of_the_clean_script_equal_their_prompt_end_copies(monkeypatch, entries):
    scenario(monkeypatch, two_chats_then_x2)
    assert cuts(entries) and all(e["equal"] and e["copies_for_key"] >= 1 for e in cuts(entries)), cuts(entries)
    assert any(c["copy_how"] == "replay" for c in checks(entries))


def test_a_later_recurrent_state_kept_by_the_retire_cut_fails_the_cut_and_the_restore(monkeypatch, entries):
    scenario(monkeypatch, two_chats_then_x2, before=cut_fault_inside(serial.SerialSlotPool, "retire_turn"))
    assert cuts(entries) and not any(e["equal"] for e in cuts(entries)), cuts(entries)
    bad = bad_rows(entries)
    assert any(c["copy_how"] == "replay" and "cut" in (c.get("reason") or "") for c in bad), summary(entries)


def test_a_row_damaged_by_the_retire_cut_is_seen(monkeypatch, entries):
    def before(patch):
        real = serial.SerialSlotPool.retire_turn
        real_cut = serial.cut_layers
        state = {"in": False}

        def cut(layers, b, point, path=""):
            out = real_cut(layers, b, point, path=path)
            if state["in"]:
                WM.W.harness().perturb_kv_row(layers, b - 1)
            return out

        @functools.wraps(real)
        def retire(self, *a, **k):
            state["in"] = True
            try:
                return real(self, *a, **k)
            finally:
                state["in"] = False
        patch.setattr(serial, "cut_layers", cut)
        patch.setattr(serial.SerialSlotPool, "retire_turn", retire)
    scenario(monkeypatch, two_chats_then_x2, before=before)
    assert cuts(entries) and not any(e["equal"] for e in cuts(entries)), cuts(entries)
    assert bad_rows(entries), summary(entries)


def test_a_faulty_cut_stored_at_the_prompt_end_without_a_replay_is_seen(monkeypatch, entries):
    def no_replay(patch):                   # the turn retires at its prompt end only (no canonical echo)
        real = serial.SerialSlotPool.retire_turn

        @functools.wraps(real)
        def retire(self, cache, ids, boundary, **k):
            return real(self, cache, ids, boundary, **{**k, "canonical_ids": None})
        patch.setattr(serial.SerialSlotPool, "retire_turn", retire)
    scenario(monkeypatch, two_chats_then_x2, before=no_replay)          # control: clean, the cut is checked
    assert cuts(entries) and all(e["equal"] and e["where"] == "the stored prompt end" for e in cuts(entries))
    assert not bad_rows(entries), summary(entries)
    entries.clear()
    scenario(monkeypatch, two_chats_then_x2,
             before=both(no_replay, cut_fault_inside(serial.SerialSlotPool, "retire_turn")))
    assert cuts(entries) and not any(e["equal"] for e in cuts(entries)), cuts(entries)


def test_two_unequal_copies_for_one_key_fail_and_say_so(monkeypatch, entries):
    """Another copy for the key that differs from the newest one: the restore is a FAIL naming it, even though the
    handed state equals the newest copy."""
    def before(patch):
        real_check = WM.Witness.check

        def check(self, req, route, n, handed, source, kinds):
            H, key = self.harness(), req.key(n)
            if self.copies.get(key):
                other = H.clone_cache(handed, used_rows_only=True)
                H.perturb_kv_row(other, n - 1)
                self.copies[key].insert(0, WM.Copy([WM.to_host(x) for x in other], req, "end", []))
            return real_check(self, req, route, n, handed, source, kinds)
        patch.setattr(WM.Witness, "check", check)
    scenario(monkeypatch, two_chats_then_x2, before=before)
    bad = bad_rows(entries)
    assert bad and all(c["copies_equal"] is False and "cannot be told" in c["reason"] for c in bad), summary(entries)


def test_a_check_whose_continuation_draws_leaves_the_next_draw_as_it_was(monkeypatch, entries):
    """The continuation draws from MLX's random state (as a sampling one would); a draw on the worker's thread after
    each request equals the same draw of a run without the witness."""
    def run(witness):
        draws, seeded = [], []

        def before(patch):
            if witness:
                H = WM.W.harness()
                lm_of = H._lm_of

                class Drawing:
                    def __init__(self, lm):
                        self._lm = lm

                    def __call__(self, *a, **k):
                        mx.eval(mx.random.uniform(shape=(1,)))
                        return self._lm(*a, **k)

                    def __getattr__(self, name):
                        return getattr(self._lm, name)
                patch.setattr(H, "_lm_of", lambda m: Drawing(lm_of(m)))
            sel, end = serial.SerialSlotPool.select, serial.SerialSlotPool.end_request

            @functools.wraps(sel)
            def select(self, *a, **k):
                if not seeded:
                    seeded.append(mx.random.seed(11))
                return sel(self, *a, **k)

            @functools.wraps(end)
            def end_request(self, *a, **k):
                out = end(self, *a, **k)
                draws.append(mx.random.uniform(shape=(4,)).tolist())        # after this request's check
                return out
            patch.setattr(serial.SerialSlotPool, "select", select)
            patch.setattr(serial.SerialSlotPool, "end_request", end_request)
        scenario(monkeypatch, two_chats_then_x2, witness=witness, before=before)
        return draws
    plain, wit = run(False), run(True)
    assert checks(entries) and not [e for e in entries if e.get("event") == "fault"]
    assert len(plain) == 3 and plain == wit, (plain, wit)


def test_the_random_state_is_put_back_after_a_draw():
    mx.random.seed(5)
    expected = mx.random.uniform(shape=(3,)).tolist()
    mx.random.seed(5)
    saved = WM.save_state(None)
    mx.random.uniform(shape=(8,))
    WM.restore_state(saved)
    assert mx.random.uniform(shape=(3,)).tolist() == expected


def observed(reqs):
    return [(r["cached"], r["tokens"]) for r in reqs]


def outermost(name, make):
    """Applied while the plan runs, i.e. outside the witness's own wrapper: `make(real)` gives the replacement."""
    def apply(monkeypatch):
        real = getattr(serial.SerialSlotPool, name)
        monkeypatch.setattr(serial.SerialSlotPool, name, functools.wraps(real)(make(real)))
    return apply


def with_plan(setup, plan=two_chats_then_x2, mp=None):
    """`setup()` patches (outside the witness); they are undone when the plan ends, before the witness is uninstalled
    (undoing later would put the witness's wrapper back on the class)."""
    def run(ask, system):
        setup()
        try:
            plan(ask, system)
        finally:
            if mp is not None:
                mp.undo()
    return run


def test_canonical_prefill_passes_arguments_result_and_exception_through(monkeypatch, entries):
    """The pool's replay callable is wrapped. Seen from the pool: same ids, same return value as without the witness;
    an exception raised inside it reaches the pool (which cuts back), and the turn's answers are unchanged."""
    def run(witness, fail):
        log = []

        def make(real):
            def retire(self, *a, **k):
                prefill = k.get("canonical_prefill")
                if callable(prefill):
                    def spy(ids, *ra, **rk):
                        try:
                            if fail:
                                raise RuntimeError("seeded replay failure")
                            out = prefill(ids, *ra, **rk)
                        except Exception as e:  # noqa: BLE001
                            log.append((tuple(ids), ra, tuple(sorted(rk)), "raised", str(e)))
                            raise
                        log.append((tuple(ids), ra, tuple(sorted(rk)), "returned", repr(out)))
                        return out
                    k = {**k, "canonical_prefill": spy}
                return real(self, *a, **k)
            return retire
        with pytest.MonkeyPatch.context() as mp:
            reqs = scenario(monkeypatch, with_plan(lambda: outermost("retire_turn", make)(mp), mp=mp), witness=witness)
        return reqs, log
    # the spy sits outside the witness's wrapper, so it is the callable the witness wraps: it sees what the pool sees
    plain, plain_log = run(False, False)
    wit, wit_log = run(True, False)
    assert plain_log and plain_log == wit_log and observed(plain) == observed(wit)
    del entries[:]
    plain_f, plain_flog = run(False, True)
    wit_f, wit_flog = run(True, True)
    assert plain_flog and plain_flog == wit_flog and observed(plain_f) == observed(wit_f)
    assert all(l[3] == "raised" for l in wit_flog)
    faults = [e for e in entries if e.get("event") == "fault"]
    assert not faults, faults
    assert not bad_rows(entries), summary(entries)
    cuts = [e for e in entries if e.get("event") == "cut"]
    assert cuts and all(e["equal"] for e in cuts) and any(e["where"] == "the stored prompt end" for e in cuts), cuts


def test_an_uncached_request_is_served_and_leaves_no_fault_or_bad_row(monkeypatch, entries):
    def make(real):
        def select(self, *a, **k):
            if not getattr(self, "_seeded_once", False) and k.get("request_id") is not None:
                self._seeded_once = True
                k = {**k, "uncached": "seeded"}
            return real(self, *a, **k)
        return select

    def run(witness):
        with pytest.MonkeyPatch.context() as mp:
            return scenario(monkeypatch, with_plan(lambda: outermost("select", make)(mp), mp=mp), witness=witness)
    plain, wit = run(False), run(True)
    assert observed(plain) == observed(wit)
    assert not [e for e in entries if e.get("event") == "fault"], [e for e in entries if e.get("event") == "fault"]
    assert not bad_rows(entries), summary(entries)


def test_a_cancel_before_the_route_line_is_not_a_fault_and_changes_nothing(monkeypatch, entries):
    seen = {"n": 0}

    def make(real):
        def select(self, *a, **k):
            seen["n"] += 1
            if seen["n"] == 2:
                k = {**k, "cancelled": lambda: True}          # cancelled before select commits to a route
            return real(self, *a, **k)
        return select

    def run(witness):
        seen["n"] = 0
        try:
            with pytest.MonkeyPatch.context() as mp:
                return scenario(monkeypatch, with_plan(lambda: outermost("select", make)(mp), mp=mp),
                                witness=witness)
        except Exception as e:  # noqa: BLE001
            return type(e).__name__
    plain, wit = run(False), run(True)
    assert (plain if isinstance(plain, str) else observed(plain)) == (wit if isinstance(wit, str) else observed(wit))
    assert not [e for e in entries if e.get("event") == "fault"], [e for e in entries if e.get("event") == "fault"]
    assert not bad_rows(entries), summary(entries)
