"""S30 / C397 frozen tests — shared helpers: the REAL (minimised, scrubbed) `rust/react` records of `tg2-m76-x-s2.a1`, builders
for their variants, a probe replay through the shared classifier, and a done-barrier driver for the chain.

Mechanism (third delivery: the candidate's, as the implementer's report describes it; the first delivery's invented seam is gone):
  probe  `token_turn_gate.reconcile(..., runaway_candidate=True)` as the p426 arm passes it; the candidate outcome / kind is
         `tool_call_runaway_candidate`, its row field `tool_call_runaway_candidate` carries the client evidence;
  server `p426_reconcile.runaway_proof(lines, data, interval)` over the item's window -> `(facts, None)` | `(None, why)`;
         the interval I is `p426_hooks.telemetry_interval(out_root)` (the receipt's `env.worker`, else the fork default 500);
  chain  at the item's DONE barrier the done hook decides: `accept` plus the sealed item record `items/<slot>[.r<i>].json`
         (verdict `reconciled`, case `tool_call_runaway`, the facts) promotes; `Disposition.harness_fault` / a hook
         infrastructure error / a missing or failing item record discards (one rerun, then `harness_fault_dnf`); the promoted
         facts sit on the accepted slot attempt (`tool_call_runaway`); `chain_rows.load_slots` scores the promoted view.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from bench import chain_core as core
from bench import chain_hooks as ch
from bench import chain_rows as cr
from bench import p426_hooks as ph
from bench import p426_reconcile as prc
from bench import token_turn_gate as tg

FIX = Path(__file__).parent / "fixtures"
KIND = "tool_call_runaway"
CANDIDATE = "tool_call_runaway_candidate"
REQUEST_HEX = "116fcac00"
REQUEST_UID = int(REQUEST_HEX, 16)                     # 4680625152: the decimal of the same id
T_REAL, M_REAL, I_REAL = 102000, 102400, 500
BODY = '{"error": "Generation ended with an incomplete tool call."}'
FACTS = dict(request_id=REQUEST_HEX, request_uid=REQUEST_UID, tokens_at_last_telemetry=T_REAL, max_tokens=M_REAL,
             telemetry_interval=I_REAL)


# ------------------------------------------------------------------------------------------------ the real records
def real_events():
    return [json.loads(line) for line in (FIX / "rust_react_events.jsonl").read_text().splitlines()]


def real_export():
    return json.loads((FIX / "rust_react_export.json").read_text())


def real_window_lines():
    return (FIX / "worker_log_window.log").read_text().splitlines()


def as_bytes(events):
    return "".join(json.dumps(e, sort_keys=True) + "\n" for e in events).encode()


# ------------------------------------------------------------------------------------------------ probe replay
def replay(events=None, export=None, *, rc=1, outcome=None, gate=None, signal_offset=None, **kw):
    """Feed `events` to a fresh stream (real parser), then `tg.reconcile` it as the p426 arm does (`runaway_candidate=True`
    unless the caller says otherwise). -> (stream, result_or_None, exception_or_None). Only TransportAbort is caught."""
    kw.setdefault("runaway_candidate", True)
    events = real_events() if events is None else events
    export = real_export() if export is None else export
    gate = gate or tg.TokenTurnGate(5)
    stream = tg.EventStream(gate)
    stream.signal_offset = signal_offset
    result = error = None
    try:
        stream.feed(as_bytes(events))
        result = tg.reconcile(stream, export, rc, outcome, **kw)
    except tg.TransportAbort as exc:
        error = exc
    return stream, result, error


def mutate_error(events, **changes):
    out = copy.deepcopy(events)
    out[-1]["error"].update(changes)
    return out


def final_assistant_error(export, error):
    out = copy.deepcopy(export)
    for m in out["messages"]:
        if m.get("type") == "assistant" and m.get("finish") == "error":
            m["error"] = copy.deepcopy(error)
            for c in m["content"]:
                if c.get("type") == "tool":
                    c["state"]["error"] = copy.deepcopy(error)
    return out


def completed_write_step(n, *, tool="write"):
    """One complete live step (start, a completed tool call with an empty input, finish) built from the real read step."""
    base = real_events()[:3]
    start, use, finish = copy.deepcopy(base)
    mid = f"msg_synth{n:03d}"
    start["part"].update(id=f"prt_s{n:03d}", messageID=mid)
    use["part"].update(partID=f"prt_u{n:03d}", id=f"tool-{n:03d}", messageID=mid, tool=tool)
    use["part"]["state"]["input"] = {}
    finish["part"].update(id=f"prt_f{n:03d}", messageID=mid)
    return [start, use, finish], mid, finish["part"]["tokens"]


def export_with_live_steps(mids_tokens, export=None):
    export = copy.deepcopy(real_export() if export is None else export)
    live = [m for m in export["messages"] if m.get("type") == "assistant" and m.get("finish") != "error"]
    template = copy.deepcopy(live[0])
    keep = [m for m in export["messages"] if m not in live]
    first_assistant = next(i for i, m in enumerate(keep) if m.get("type") == "assistant")
    made = []
    for mid, tokens in mids_tokens:
        m = copy.deepcopy(template)
        m["id"], m["tokens"] = mid, copy.deepcopy(tokens)
        made.append(m)
    export["messages"] = keep[:first_assistant] + made + keep[first_assistant:]
    return export


def real_replay(**kw):
    return replay(real_events(), real_export(), **kw)


def candidate_marker(stream, result):
    """Loose probe-side evidence that the result IS the candidate: the candidate kind is the gate's primary outcome."""
    return stream.gate.primary == CANDIDATE and CANDIDATE in stream.gate.flags


# ------------------------------------------------------------------------------------------------ the server's record
def build_window(*, T=T_REAL, M=M_REAL, I=I_REAL, failed=True, correlated=True, open_requests=1, request=REQUEST_HEX,
                 repeat_failure=1) -> bytes:
    """The real window's shape, parameterised: the first (completed) request, then the runaway request with telemetry every `I`
    tokens up to `T`, optionally further still-open requests, and the `Request failed` line(s). `correlated=False`: the
    telemetry carries another request's uid."""
    lines = real_window_lines()
    completed = next(ln for ln in lines if "Request completed" in ln)
    started = next(ln for ln in lines if "Request started" in ln)
    queued = next(ln for ln in lines if "Generation queued" in ln).replace(REQUEST_HEX, request).replace(
        "max_tokens=102400", f"max_tokens={M}")
    prefill = next(ln for ln in lines if "Prefill started" in ln).replace(REQUEST_HEX, request)
    tele = next(ln for ln in lines if "Stream Telemetry" in ln)
    failed_ln = next(ln for ln in lines if "Request failed" in ln)
    error_ln = next(ln for ln in lines if "stream generation failed" in ln)
    uid = int(request, 16) if correlated else int(request, 16) + 4096
    out = [completed, started, queued, prefill]
    counts = list(range(I, T + 1, I)) if I > 0 else []
    if not counts or counts[-1] != T:
        counts.append(T)
    for n in counts:
        out.append(tele.replace("uid=4680625152", f"uid={uid}").replace("tokens=500", f"tokens={n}"))
    for k in range(open_requests - 1):
        other = f"116fcb{k:03x}"
        out += [started, queued.replace(request, other), prefill.replace(request, other)]
        out.append(tele.replace("uid=4680625152", f"uid={int(other, 16)}"))
    if failed:
        out += [failed_ln] * repeat_failure + [error_ln]
    return ("\n".join(out) + "\n").encode()


def proof(data, interval=I_REAL):
    """The candidate's server-record proof over a window: `(facts, None)` | `(None, why)` (a parse error is a refusal too)."""
    try:
        return prc.runaway_proof(prc.parse_log(data), data, interval)
    except prc.LogParseError as exc:
        return None, f"unparseable: {exc}"


# ------------------------------------------------------------------------------------------------ the done barrier
def candidate_row(item, passed=False):
    return dict(id=f"python/{item}", passed=passed, converged=False, nonconv_kind=CANDIDATE, nonconv_flags=[CANDIDATE],
                tool_call_runaway_candidate=dict(message_id="msg_x", tool_part_id="p", tool="write", rc=1, requests_started=3))


class DoneHooks(ch.ChainHooks):
    """The done hook's decision at the barrier (the real hook's reconciliation is out of scope here): `done` is a Disposition,
    a string (a hook infrastructure error with that cause) or None (accept). The §4.3 DNF reconciliation must never be reached."""

    def __init__(self, done=None):
        self.done = done

    def before_attempt(self, slot, context=None):
        return ch.Disposition.accept()

    def after_attempt(self, slot, done, context=None):
        if self.done is None:
            return ch.Disposition.accept()
        if isinstance(self.done, ch.Disposition):
            return self.done
        raise ch.HookInfrastructureError(self.done)

    def dnf_problems(self, *a, **k):
        raise AssertionError("a tool_call_runaway candidate must never enter the §4.3 DNF reconciliation")


def write_item_record(root, slot, rindex=0, *, facts=None, verdict="reconciled", case=prc.RUNAWAY_CASE):
    """The sealed item record the done hook writes for a candidate (`items/<slot>[.r<i>].json`)."""
    return ph.write_exclusive(Path(root) / ph.ITEMS_DIR / ph.record_name(slot, rindex, "json"),
                              dict(slot=slot, verdict=verdict, case=case, problems=[],
                                   tool_call_runaway=dict(FACTS if facts is None else facts, interval_source="fork default")))


def run_done_barrier(tmp_path, monkeypatch, *, name="a", rindex=0, done=None, record="good", facts=None, row=None,
                     policy="p426_continue", prior_dnf=0, chain=None, k=0, bar=None):
    """One candidate item through the chain's done barrier (`pump_barrier`, ready then done). `record`: "good" (sealed, reconciled
    case tool_call_runaway with `facts`), "missing", "unreconciled". Returns (chain, barrier). ChainAbort propagates."""
    from bench.tests import test_s27_fe_chain as FE
    c = chain if chain is not None else FE.bare(tmp_path, policy=policy)
    if chain is None:
        c.hooks = DoneHooks(done)
        c.web_record, c.web_rules = (lambda *a, **k: {}), (lambda arm: None)
        c.p426_dnf = [dict(slot=f"{FE.BASE}|old{n}", session="s1", language="python", arm="A") for n in range(prior_dnf)]
        bar = FE.barrier(tmp_path, c, rindex=rindex, names=(name,))
    slot = f"{FE.BASE}|{name}"
    if record == "good":
        write_item_record(tmp_path, slot, rindex, facts=facts)
    elif record == "unreconciled":
        write_item_record(tmp_path, slot, rindex, facts=facts, verdict="invalid")
    monkeypatch.setattr(core.cr, "read_rows", lambda p: [row or candidate_row(name)])
    (tmp_path / f"b.item{k}.ready").write_text("{}")
    c.pump_barrier(bar)
    (tmp_path / f"b.item{k}.done").write_text(json.dumps({"id": f"python/{name}"}))
    c.pump_barrier(bar)
    return c, bar


def promoted_attempts(chain):
    return [a for a in chain.progress["slot_attempts"] if a.get(KIND)]


def stop_of(tmp_path, k=0):
    p = tmp_path / f"b.item{k}.stop"
    return json.loads(p.read_text()) if p.exists() else None


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from walk(v)
