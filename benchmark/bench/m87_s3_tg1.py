"""M87 stage 3, part D 3 (`docs/specs/s46-m87-s3-certify.md`): tg1 on the shipped cache against APC, from two chain out-roots.

  python -m bench.m87_s3_tg1 compare --shipped <out-root> --apc <out-root> --out <json>
      [--stack-commit <shipped sha>:<apc sha>] [--fork-commit <src/mlx-vlm|src/mlx-serve>=<shipped sha>:<apc sha> ...]
      [--workdir <dir>]
  python -m bench.m87_s3_tg1 check --root <out-root> --cache shipped|apc [--workdir <dir>]

`compare` refuses two arms of different shape (both run one item per probe invocation), an arm with any `check` problem, and
arms whose identity differs in anything but the cache and the commits named on the command line, then writes per session: the
strict pass rate per arm, the paired difference (APC - shipped) with its interval (`stats.paired_session_delta`, clustered by
item), the C173 rule (`m76_rule.verdict`: PASS when the point is at least -5 pp and the loss bound at most 10 pp; LOSS; else
UNDECIDED), the runaway flags, tokens read and reused, wall time, the same-seed reload control, and the requests whose whole
visible input is equal in both arms, compared byte by byte. The verdict (`decide`) is the rule on s1 + s2 jointly with each
session beside it (PASS only without a LOSS session; a smoke or a missing session / control is `diagnostic`); beside it the
`certification` state is always `pending`, with what is open. `check` is the dry check of one arm (a smoke): what must hold in
its records for a leg to count; on APC every item of two or more requests must show a restore from the pool in its bracket
(the counters and the worker's route lines between the pool reset and the item's end). Both read rows only through
`bench.chain_rows`; the registry diff of the two arms is recorded as not checked here.
rc 0 = written / passed; rc 2 + one stderr line `REFUSED: <reason>` (compare writes nothing; check lists every problem).
No absolute path, user or host name enters the record: out-roots are written relative to `$STACK_WORKDIR` or by name.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
from pathlib import Path

from bench import chain_ops as co
from bench import chain_rows as cr

SCHEMA = "m87-s3-tg1-compare/1"
ROLES = ("shipped", "apc")
CERTIFYING = ("s1", "s2")                    # the two independently loaded sessions; `reload` is the same-seed control of s1
CONTROL = ("s1", "reload")
TAX = ("budget_hit", "turn_cap", "exec_timeout")
EXACT_ALPHA = 0.05                           # the zero-discordance exact bound (C173), beside the 95 % two-sided interval
SUBMODULES = ("src/mlx-vlm", "src/mlx-serve")
MESSAGE_METHOD = (
    "per item, the requests are the verified export's assistant messages in order (one per request; recorded requests of "
    "the row's request_usage the export lacks are appended with no output). Output = the ordered parts: reasoning text "
    "(the export holds it), text, tool name + JSON input, and the finish; environment = per tool call its input and result "
    "(status and output, or the error text of a failed call). Request k's whole visible input is equal in both arms when "
    "every earlier request is equal in output and environment (the system prompt, task and frozen date are equal by the "
    "identity check) and, where both rows' request_usage name it, its prompt token count after rendering is equal. Every "
    "request stands in the denominator (per item the larger count; an item without a transcript in one arm counts the "
    "other's); requests whose input could not be shown equal, or with no visible output, are listed with their reason. "
    "Share = equal-input requests / all requests.")
REGISTRY_DIFF = ("not checked by this tool: the two registry_sha256 are recorded; the designer keeps the diff of the two "
                 "registries (it must be the two APC keys alone)")
TOKEN_METHOD = ("read = row traffic.input_tokens_incremental (the prompt tokens the server prefilled); prompt = the sum of the row's "
                "request_usage prompt tokens; reused = prompt - read")
PANEL = ("not computed here: no existing panel command takes chain out-roots; `bench.p426_panel` / `bench.m76_aa_panel` bind "
         "their sides through committed B8 records and harvested evidence (an evidence ref), so the two out-roots are harvested first")


class Refused(Exception):
    pass


# ---------------------------------------------------------------- reading one arm
def _json(path, what):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise Refused(f"{what} unreadable ({type(exc).__name__})") from None


def _resolve(root, rel):
    p = Path(rel)
    return p if p.is_absolute() else Path(root) / p


def portable(path, workdir):
    p = Path(path).resolve()
    if workdir:
        wd = Path(workdir).resolve()
        if p == wd or wd in p.parents:
            return "$STACK_WORKDIR/" + p.relative_to(wd).as_posix()
    return p.name


def _params(doc):
    return ((doc.get("chain_config") or {}).get("schedule") or {}).get("params") or {}


def cache_of(doc):
    return _params(doc).get("cache", "shipped")


def shape_of(doc):
    """`one_item` when the chain ran one item per probe invocation (always on APC; on shipped by option), else `many`."""
    return "one_item" if _params(doc).get("one_item_per_invocation") is True else "many"


def load_arm(root, role, workdir=None):
    """One finished chain out-root: its record, the scored slots (`chain_rows`) and the manifest of every counted invocation."""
    root = Path(root)
    doc = _json(root / "chain.json", f"{role}: chain.json")
    if doc.get("status") != "finished" or doc.get("rc") != 0:
        raise Refused(f"{role}: the chain did not finish (status {doc.get('status')!r}, rc {doc.get('rc')!r})")
    if cache_of(doc) != role:
        raise Refused(f"{role}: the out-root's chain ran with cache {cache_of(doc)!r}")
    try:
        table = cr.load_slots(doc, root)
    except cr.ChainRowsError as exc:
        raise Refused(f"{role}: the rows do not load ({exc})") from None
    if table.running or table.blocked or table.pending_reruns:
        raise Refused(f"{role}: slots are running, blocked or pending a re-run")
    invs = [r for r in doc["progress"]["invocations"] if r["status"] in cr.COUNTED_STATUSES]
    mans = [(rec, _json(_resolve(root, rec["manifest"]), f"{role}: manifest {Path(rec['manifest']).name}")) for rec in invs]
    return dict(role=role, root=root, doc=doc, table=table, invocations=invs, manifests=mans, workdir=workdir)


def slot_key(slot):
    """(session, '<model>::<lang>/<item>') of a `config|arm|model|session|lang|item` slot."""
    parts = slot.split("|")
    if len(parts) != 6:
        raise Refused(f"slot {slot!r} is not a tg1 slot")
    _, _, model, session, lang, item = parts
    return session, f"{model}::{lang}/{item}"


def strict(scored):
    """acc_strict: a passed AND converged row; an exhausted slot or a DNF is a strict fail."""
    row = scored.row or {}
    return 0 if scored.strict_fail or scored.source != "row" else int(row.get("passed") is True and row.get("converged") is True)


def by_session(arm):
    out = {}
    for slot, scored in arm["table"].scored.items():
        s, key = slot_key(slot)
        out.setdefault(s, {})[key] = scored
    return out


def _evidence(row, kind, workdir, where):
    """Bytes of the row's `<kind>` evidence file (`events` / `export`), verified against the row's evidence_sha256."""
    field = {"events": "events_path", "export": "transcript_path"}[kind]
    rel = row.get(field)
    want = (row.get("evidence_sha256") or {}).get(kind)
    if not isinstance(rel, str) or not isinstance(want, str):
        raise Refused(f"{where}: the row records no {kind} file or sha256")
    path = co.resolve_portable(rel, workdir) if workdir else Path(rel)
    try:
        data = Path(path).read_bytes()
    except OSError:
        raise Refused(f"{where}: the {kind} file is missing (run on the box before harvest, with --workdir)") from None
    if hashlib.sha256(data).hexdigest() != want:
        raise Refused(f"{where}: the {kind} file does not match the row's evidence_sha256")
    return data


def _canon(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def assistant_messages(doc, where):
    """The export's assistant messages, one per request (`arm_opencode.request_classes`), in order, normalized to
    dict(id, tokens, finish, parts): the opencode v2 shape the tg1 probe writes (`messages[]` with `type: assistant`,
    `tokens`, `content[]` of `reasoning` / `text` / `tool` parts) and the older `info.role` / `parts[]` shape."""
    if not isinstance(doc, dict) or not isinstance(doc.get("messages"), list):
        raise Refused(f"{where}: the export has no messages list")
    out = []
    for m in doc["messages"]:
        if not isinstance(m, dict):
            continue
        info = m.get("info") if isinstance(m.get("info"), dict) else None
        if (info or {}).get("role") == "assistant":
            out.append(dict(id=info.get("id"), tokens=info.get("tokens"), finish=info.get("finish"), parts=m.get("parts") or []))
        elif m.get("type") == "assistant":
            out.append(dict(id=m.get("id"), tokens=m.get("tokens"), finish=m.get("finish"), parts=m.get("content") or []))
    return out


def export_doc(row, workdir, where):
    try:
        return json.loads(_evidence(row, "export", workdir, where))
    except ValueError:
        raise Refused(f"{where}: the export is not JSON") from None


def first_request_reuse(row, workdir, where):
    """cache.read of the item's first assistant message (its first request), from the verified export; None when absent."""
    msgs = assistant_messages(export_doc(row, workdir, where), where)
    if not msgs:
        return None
    read = ((msgs[0]["tokens"] or {}).get("cache") or {}).get("read") if isinstance(msgs[0]["tokens"], dict) else None
    return read if isinstance(read, int) else None


def request_count(row, workdir, where):
    """The item's recorded requests: the export's assistant messages, or the row's request_usage when it names more."""
    usage = row.get("request_usage") if isinstance(row.get("request_usage"), list) else []
    return max(len(assistant_messages(export_doc(row, workdir, where), where)), len(usage))


def _served(rec):
    """(restored anything, what the bracket shows) of an APC invocation record's `apc_served` bracket."""
    br = rec.get("apc_served")
    if not isinstance(br, dict):
        return False, "no APC bracket recorded (counters after the reset and after the item)"
    delta, routes = br.get("delta") or {}, br.get("routes") or {}
    restored = (any(isinstance(v, int) and v > 0 for v in delta.values())
                or (isinstance(br.get("route_restored_tokens"), int) and br["route_restored_tokens"] > 0))
    return restored, f"counters delta {delta}, routes {routes}, route restored_tokens {br.get('route_restored_tokens')}"


# ---------------------------------------------------------------- the arm's own facts (`check`, and both sides of `compare`)
def arm_problems(arm):
    """What must hold in one arm's records for its leg to count (strict: a missing fact is a problem)."""
    role, p = arm["role"], []
    one = role == "apc" or shape_of(arm.get("doc") or {}) == "one_item"
    for rec, man in arm["manifests"]:
        rt = man.get("runtime") or {}
        fp = rt.get("arm_identity") if isinstance(rt.get("arm_identity"), dict) else {}
        p += [f"{Path(rec['file']).name}: {x}" for x in co.cache_fact_problems(role, rt.get("apc_enabled"), fp, strict=True)]
        reset = rec.get("apc_pool_reset")
        if one and len(rec["expected_slots"]) != 1:
            p.append(f"{Path(rec['file']).name}: {len(rec['expected_slots'])} items in one invocation (the arm's shape is one "
                     "item per invocation)")
        if role == "apc":
            if not (isinstance(reset, dict) and reset.get("enabled") is True and reset.get("status") == "cleared"):
                p.append(f"{Path(rec['file']).name}: no recorded pool reset (cleared) before the invocation")
        elif reset is not None or rec.get("apc_served") is not None:
            p.append(f"{Path(rec['file']).name}: a shipped invocation records an APC pool reset or bracket")
    recs = {}
    for rec, _ in arm["manifests"]:
        recs.setdefault(rec.get("file"), rec)
    for slot, scored in sorted(arm["table"].scored.items()):
        if scored.source != "row":
            continue
        where = f"{role} {slot}"
        read = first_request_reuse(scored.row, arm["workdir"], where)
        if read != 0:
            p.append(f"{slot}: the item's first request reused {read!r} cached tokens (an item starts from no other state)")
        if role != "apc":
            continue
        n = request_count(scored.row, arm["workdir"], where)
        if n < 2:
            continue                       # a single request starts cold on either cache: nothing to restore
        rec = recs.get(getattr(scored, "file", None))
        restored, shown = _served(rec) if rec is not None else (False, "no counted invocation record holds the row")
        if not restored:
            p.append(f"{slot}: not an APC item: {n} requests and nothing restored from the pool ({shown})")
    return p


# ---------------------------------------------------------------- identity
def _fp_core(fp):
    """The worker fingerprint without what the cache owns: the APC state, the two registry keys, the two worker flags."""
    fp = copy.deepcopy(fp if isinstance(fp, dict) else {})
    fp.pop("apc", None)
    if isinstance(fp.get("entry"), dict):
        for k in co.APC_KEYS:
            fp["entry"].pop(k, None)
    if isinstance(fp.get("flags"), dict):
        for f in co.APC_FLAGS.values():
            fp["flags"].pop(f, None)
    return fp


def _one(values, what):
    vals = {json.dumps(v, sort_keys=True) for v in values}
    if len(vals) != 1:
        raise Refused(f"{what}: the arm's manifests disagree ({len(vals)} values)")
    return json.loads(vals.pop())


def identity(arm):
    doc, mans = arm["doc"], [m for _, m in arm["manifests"]]
    if not mans:
        raise Refused(f"{arm['role']}: no counted invocation")
    cfg = copy.deepcopy(doc.get("chain_config") or {})
    ((cfg.get("schedule") or {}).get("params") or {}).pop("cache", None)
    fam = cfg.get("out_root_family")                   # the cache owns its out-root family (`<base>-apc`)
    if isinstance(fam, str) and cache_of(doc) == "apc" and fam.endswith("-apc"):
        cfg["out_root_family"] = fam[: -len("-apc")]
    git = [m.get("git") or {} for m in mans]
    models = sorted({m.get("model") for m in mans})
    return dict(
        chain_config=cfg, predictor=doc.get("predictor"), mode=doc.get("mode"), smoke=doc.get("smoke"),
        lifecycle={k: v for k, v in (doc.get("lifecycle") or {}).items() if k != "chain_config"},
        campaign_core=(doc.get("artifacts") or {}).get("campaign_core"), frozen_prompt_date=doc.get("frozen_prompt_date"),
        policy_sha256=doc.get("policy_sha256"), pinned={k: v for k, v in (doc.get("pinned") or {}).items() if k != "registry_sha256"},
        runtime=_one([co.runtime_identity(m) for m in mans], f"{arm['role']}: pinned runtime fields"),
        sampling_profile=_one([(m.get("runtime") or {}).get("sampling_profile", m.get("sampling_profile")) for m in mans],
                              f"{arm['role']}: sampling profile"),
        fingerprint={mod: _one([_fp_core((m.get("runtime") or {}).get("arm_identity")) for m in mans if m.get("model") == mod],
                               f"{arm['role']}: worker fingerprint of {mod}") for mod in models},
        stack_head=_one([g.get("stack_head") for g in git], f"{arm['role']}: git.stack_head"),
        submodules=_one([g.get("submodules") for g in git], f"{arm['role']}: git.submodules"),
        serving_path=_one([g.get("serving_path") for g in git], f"{arm['role']}: git.serving_path"))


def _named(pair, a, b):
    return pair is not None and all(isinstance(x, str) and len(y) >= 7 and x.startswith(y)
                                    for x, y in ((a, pair[0]), (b, pair[1])))


def identity_problems(a, b, *, stack=None, forks=None):
    """Every difference of the shipped (a) and APC (b) identities that is neither the cache nor a commit named on the command
    line. Returns (problems, allowed differences)."""
    forks, problems, allowed = dict(forks or {}), [], {}
    for k in ("chain_config", "predictor", "mode", "smoke", "lifecycle", "campaign_core", "frozen_prompt_date",
              "policy_sha256", "pinned", "runtime", "sampling_profile", "fingerprint"):
        if a[k] != b[k]:
            problems.append(f"{k} differs")
    if a["stack_head"] != b["stack_head"]:
        if _named(stack, a["stack_head"], b["stack_head"]):
            allowed["stack_head"] = [a["stack_head"], b["stack_head"]]
        else:
            problems.append(f"git.stack_head differs ({str(a['stack_head'])[:12]} / {str(b['stack_head'])[:12]}) and is not named "
                            "by --stack-commit")
    subs_a, subs_b = a["submodules"] or {}, b["submodules"] or {}
    sp_a, sp_b = a["serving_path"] or {}, b["serving_path"] or {}
    for sub in sorted(set(subs_a) | set(subs_b) | set(sp_a) | set(sp_b)):
        ca, cb = subs_a.get(sub), subs_b.get(sub)
        if ca != cb:
            if _named(forks.get(sub), ca, cb):
                allowed[sub] = [ca, cb]
            else:
                problems.append(f"git.submodules {sub} differs and is not named by --fork-commit")
        elif sp_a.get(sub) != sp_b.get(sub):
            problems.append(f"git.serving_path {sub} differs at the same commit")
    return problems, allowed


# ---------------------------------------------------------------- statistics
def _verdict(result):
    from bench import m76_rule
    v = m76_rule.verdict_of(result, exact_alpha=EXACT_ALPHA)
    return dict(v.as_dict(), loss_bound_pp=round(100 * v.loss_bound, 3))


def combine(joint, per_session):
    """The tg1 verdict (spec D 3; designer, round 2): the C173 rule on the certifying sessions jointly (as in M76), and each
    session by itself beside it. PASS only when the joint result is PASS and no session is LOSS; a joint PASS with a LOSS
    session is UNDECIDED (and says why); a joint LOSS is LOSS; else the joint result."""
    losing = sorted(s for s, v in per_session.items() if v == "LOSS")
    if joint == "PASS" and losing:
        return dict(verdict="UNDECIDED", why=f"the joint result is PASS but session(s) {losing} by itself is LOSS")
    return dict(verdict=joint, why=f"the joint result is {joint}" + (f"; session(s) {losing} LOSS" if losing else ""))


def paired(b_map, a_map, sessions):
    """APC - shipped over items x sessions (`paired_session_delta`, items resampled with their session vectors). `c173` is
    the rule on these sessions jointly; over two or more sessions `verdict` is `combine` of it with each session's own."""
    from bench import stats
    items = sorted(set.intersection(*[set(b_map[s]) for s in sessions] + [set(a_map[s]) for s in sessions]))
    if not items:
        return None
    a = {i: {s: a_map[s][i] for s in sessions} for i in items}
    b = {i: {s: b_map[s][i] for s in sessions} for i in items}
    res = stats.paired_session_delta(a, b, iters=10000, seed=426)       # a - b = APC - shipped
    out = {k: res[k] for k in ("delta", "lo", "hi", "n_items", "n_sessions", "degenerate", "discordant_items",
                               "discordance_upper")}
    out["c173"] = _verdict(res)
    if len(sessions) == 1:
        out["verdict"] = out["c173"]
        return out
    per = {s: paired(b_map, a_map, [s]) for s in sessions}
    out["per_session"] = {s: None if r is None else {k: r[k] for k in ("delta", "lo", "hi", "n_items")} | dict(
        verdict=r["c173"]["verdict"], loss_bound_pp=r["c173"]["loss_bound_pp"]) for s, r in per.items()}
    out["verdict"] = dict(combine(out["c173"]["verdict"], {s: (r or {}).get("verdict") for s, r in out["per_session"].items()}),
                          joint=out["c173"]["verdict"])
    return out


def decide(bm, am, *, smoke, sessions):
    """The record's verdict: `paired` on the two certifying sessions jointly (each beside it), and `diagnostic`, never
    PASS, for a smoke, a missing certifying session or a missing reload control."""
    cert = [s for s in CERTIFYING if s in sessions]
    diag = []
    if smoke:
        diag.append("a smoke")
    missing = [s for s in CERTIFYING if s not in sessions]
    if missing:
        diag.append(f"certifying session(s) {missing} missing")
    if "reload" not in sessions:
        diag.append("the same-seed reload control is missing")
    numbers = paired(bm, am, cert) if cert else None
    if diag:
        result, why = "diagnostic", "; ".join(diag)
    elif numbers is None:
        result, why = "diagnostic", "no item is paired in every certifying session"
    else:
        result, why = numbers["verdict"]["verdict"], numbers["verdict"]["why"]
    return dict(result=result, why=why, certifying_sessions=cert, paired=numbers,
                rule="C173 on s1 + s2 jointly (APC - shipped, items resampled with their session vectors, as in M76): PASS "
                     "when point >= -5 pp and loss bound <= 10 pp; LOSS when the interval is below 0 and the point below "
                     "-5 pp; else UNDECIDED. PASS only if no session by itself is LOSS (else UNDECIDED); a smoke, a missing "
                     "certifying session or reload control is diagnostic")


def certification(sessions):
    """Beside the number: the state is always `pending` here; `open` lists every message that differs on equal input (by
    session and item) and the two-judge panel. This tool never closes it."""
    open_ = []
    for s, rec in sorted(sessions.items()):
        for it in rec["messages"]["items"]:
            first = it.get("first_difference") or {}
            if first.get("kind") == "generation":
                open_.append(dict(kind="message_differs_on_equal_input", session=s, item=it["id"], k=first.get("k"),
                                  byte=first.get("byte")))
    open_.append(dict(kind="two_judge_panel", what=PANEL))
    return dict(state="pending", open=open_)


def _flags(row):
    flags = set(row.get("nonconv_flags") or [])
    if row.get("nonconv_kind"):
        flags.add(row["nonconv_kind"])
    return flags


def describe(slots):
    """Per arm and session: strict rate, runaway flags, tokens, wall time (descriptive)."""
    rows = [s.row or {} for s in slots.values()]
    n = len(slots)
    flags = {}
    for s in slots.values():
        for f in _flags(s.row or {}):
            flags[f] = flags.get(f, 0) + 1
    tok = dict(read=0, prompt=0, rows_without=0)
    for r in rows:
        inc = (r.get("traffic") or {}).get("input_tokens_incremental")
        usage = r.get("request_usage")
        if not isinstance(inc, int) or not isinstance(usage, list):
            tok["rows_without"] += 1
            continue
        tok["read"] += inc
        tok["prompt"] += sum(int(u[2]) for u in usage)
    tok["reused"] = tok["prompt"] - tok["read"] if tok["rows_without"] < n else None
    walls = [r["wall_s"] for r in rows if isinstance(r.get("wall_s"), (int, float))]
    return dict(n=n, strict_passes=sum(strict(s) for s in slots.values()),
                strict_rate=(sum(strict(s) for s in slots.values()) / n) if n else None,
                dnf=sum(1 for s in slots.values() if s.source != "row"),
                runaway=dict(flags={k: flags.get(k, 0) for k in sorted(set(TAX) | set(flags))},
                             union=sum(1 for s in slots.values() if _flags(s.row or {}))),
                tokens=dict(tok, method=TOKEN_METHOD), wall_s=dict(total=round(sum(walls), 3), n=len(walls)))


# ---------------------------------------------------------------- messages
def _tool_result(state):
    """What the agent saw of a finished tool call: its status and its output, or its error text (a failed call's error
    is part of the next request's input)."""
    return _canon({k: state[k] for k in ("status", "output", "content", "error") if k in state})


def export_messages(doc, where):
    """[(messageID, output parts, environment)] per request (assistant message) of an export. Output = the ordered parts:
    reasoning text, text, tool name + JSON input (any other part by its type and text) and the message's finish; environment
    = per tool call its name, input and result (`_tool_result`). Part ids and times are not compared (they differ per run)."""
    out = []
    for m in assistant_messages(doc, where):
        gen, env = [], []
        for part in m["parts"]:
            if not isinstance(part, dict):
                continue
            kind = part.get("type")
            if kind in ("reasoning", "text"):
                gen.append([kind, part.get("text")])
            elif kind == "tool":
                state = part.get("state") if isinstance(part.get("state"), dict) else {}
                name = part.get("name", part.get("tool"))
                gen.append(["tool", name, _canon(state.get("input"))])
                env.append([name, _canon(state.get("input")), _tool_result(state)])
            else:
                gen.append([str(kind), part.get("text")])
        gen.append(["finish", m.get("finish")])
        out.append((m["id"], gen, env))
    return out


def ordered_messages(data, where):
    """[(messageID, output parts, environment)] of one item: from an export (a JSON object with `messages`,
    `export_messages`), else from an opencode events file (its `text` / `tool_use` events grouped by part.messageID in
    first-appearance order; reasoning is not in the events)."""
    from bench import p426_signals_divergence as D
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"{where}: the file is not UTF-8") from None
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None
    if isinstance(doc, dict) and "messages" in doc:
        return export_messages(doc, where)
    order, msgs = [], {}
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            raise Refused(f"{where}: events line {n} is not JSON") from None
        if not isinstance(ev, dict) or ev.get("type") not in ("text", "tool_use"):
            continue
        part = ev.get("part") if isinstance(ev.get("part"), dict) else {}
        mid = part.get("messageID")
        if not isinstance(mid, str) or not mid:
            raise Refused(f"{where}: events line {n} has no part.messageID")
        if mid not in msgs:
            order.append(mid)
            msgs[mid] = ([], [])
        gen, env = msgs[mid]
        if ev["type"] == "text":
            if not isinstance(part.get("text"), str):
                raise Refused(f"{where}: events line {n} is a text event without part.text")
            gen.append(["text", part["text"]])
        else:
            try:
                state = D._tool_state(part, where, n)
            except Exception as exc:  # noqa: BLE001 -- the p426 helper raises its own refusal type
                raise Refused(str(exc)) from None
            gen.append(["tool", part.get("tool"), D._input_json(state)])
            env.append([part.get("tool"), D._input_json(state), _tool_result(state)])
    return [(m, msgs[m][0], msgs[m][1]) for m in order]


def _bytes(parts):
    return json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()


def _first_byte(x, y):
    return next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))


def prompts_of(row):
    return {u[0]: u[2] for u in row.get("request_usage") or [] if isinstance(u, list) and len(u) >= 3}


def compare_item(b_msgs, a_msgs, b_prompts, a_prompts):
    """(equal-input messages, of them byte-identical, the first difference) for one item, shipped (b) against APC (a)."""
    equal = identical = 0
    for k in range(min(len(b_msgs), len(a_msgs))):
        (mb, gb, eb), (ma, ga, ea) = b_msgs[k], a_msgs[k]
        pb, pa = b_prompts.get(mb), a_prompts.get(ma)
        if pb is not None and pa is not None and pb != pa:
            return equal, identical, dict(k=k, kind="prompt_tokens", shipped=pb, apc=pa)
        equal += 1
        xb, xa = _bytes(gb), _bytes(ga)
        if xb != xa:
            return equal, identical, dict(k=k, kind="generation", byte=_first_byte(xb, xa),
                                          shipped_sha256=hashlib.sha256(xb).hexdigest(), apc_sha256=hashlib.sha256(xa).hexdigest())
        identical += 1
        if eb != ea:
            tool = next((x[0] for x, y in zip(eb, ea) if x != y), None)
            return equal, identical, dict(k=k, kind="environment", tool=tool)
    if len(b_msgs) == len(a_msgs):
        return equal, identical, dict(k=None, kind="identical")
    return equal, identical, dict(k=min(len(b_msgs), len(a_msgs)), kind="cutoff", shipped=len(b_msgs), apc=len(a_msgs))


WHY_AFTER = {"generation": "after a message whose output differs", "environment": "after a tool result that differs",
             "prompt_tokens": "its rendered prompt token count differs", "cutoff": "the other arm made no such request"}


def _unproven(first, total):
    """[{from, to, why}] of the requests whose input could not be shown equal, from the item's first difference."""
    kind, k = first["kind"], first["k"]
    if kind == "identical":
        return []
    start = k if kind in ("prompt_tokens", "cutoff") else k + 1
    return [dict(k_from=start, k_to=total - 1, why=WHY_AFTER[kind])] if start < total else []


def _requests(row, workdir, where):
    """The item's requests from its verified export; recorded requests (`request_usage`) the export lacks are appended
    as requests with no visible output."""
    msgs = export_messages(export_doc(row, workdir, where), where)
    seen = {m[0] for m in msgs}
    extra = [u[0] for u in row.get("request_usage") or [] if isinstance(u, list) and u and u[0] not in seen]
    return msgs + [(rid, [], []) for rid in extra], len(extra)


def compare_messages(b_slots, a_slots, workdir, session):
    """Per item: the requests (the export's assistant messages, every recorded request) of both arms compared in order.
    Every request stands in the denominator (sum over items of the larger request count; an item without a transcript in
    one arm counts the other arm's). Requests whose input could not be shown equal, and requests with no visible output,
    are listed with their reason."""
    items, totals = [], dict(messages=0, equal_input=0, identical=0, not_equal_input=0)
    for key in sorted(set(b_slots) | set(a_slots)):
        sb, sa = b_slots.get(key), a_slots.get(key)
        have = {r: s for r, s in (("shipped", sb), ("apc", sa)) if s is not None and s.source == "row"}
        if len(have) < 2:
            got = {r: _requests(s.row, workdir, f"{r} {session} {key}")[0] for r, s in have.items()}
            n = max((len(v) for v in got.values()), default=0)
            missing = [r for r in ROLES if r not in have]
            listed = [dict(k_from=0, k_to=n - 1, why=f"no transcript in the {' and '.join(missing)} arm (DNF)")] if n else []
            totals["messages"] += n
            totals["not_equal_input"] += n
            items.append(dict(id=key, kind="not_compared", why=f"a DNF in the {' and '.join(missing)} arm", requests=n,
                              listed=listed))
            continue
        (mb, xb), (ma, xa) = (_requests(sb.row, workdir, f"shipped {session} {key}"),
                              _requests(sa.row, workdir, f"apc {session} {key}"))
        eq, ident, first = compare_item(mb, ma, prompts_of(sb.row), prompts_of(sa.row))
        n = max(len(mb), len(ma))
        listed = _unproven(first, n)
        silent = [k for k in range(n) if all(k >= len(m) or not [g for g in m[k][1] if g[0] != "finish"] for m in (mb, ma))]
        listed += [dict(k_from=k, k_to=k, why="no visible output in either arm") for k in silent]
        totals["messages"] += n
        totals["equal_input"] += eq
        totals["identical"] += ident
        totals["not_equal_input"] += n - eq
        items.append(dict(id=key, messages_shipped=len(mb), messages_apc=len(ma), equal_input=eq, identical=ident,
                          first_difference=first, listed=listed, recorded_not_in_export=dict(shipped=xb, apc=xa)))
    t = totals
    return dict(t, share_equal_input=(t["equal_input"] / t["messages"]) if t["messages"] else None,
                equal_input_not_identical=t["equal_input"] - t["identical"],
                items_differing_on_equal_input=[it["id"] for it in items
                                                if (it.get("first_difference") or {}).get("kind") == "generation"],
                items=items)


# ---------------------------------------------------------------- compare
def compare(shipped_root, apc_root, *, stack=None, forks=None, workdir=None):
    if Path(shipped_root).resolve() == Path(apc_root).resolve():
        raise Refused("--shipped and --apc name the same out-root")
    b, a = load_arm(shipped_root, "shipped", workdir), load_arm(apc_root, "apc", workdir)
    shapes = {arm["role"]: shape_of(arm["doc"]) for arm in (b, a)}
    if shapes["shipped"] != shapes["apc"]:
        raise Refused(f"the arms ran in different shapes (shipped {shapes['shipped']}, apc {shapes['apc']}): run the shipped "
                      "arm with --one-item-per-invocation")
    for arm in (b, a):
        bad = arm_problems(arm)
        if bad:
            raise Refused(f"{arm['role']}: {len(bad)} problem(s): " + "; ".join(bad))
    problems, allowed = identity_problems(identity(b), identity(a), stack=stack, forks=forks)
    if problems:
        raise Refused("the arms differ in more than the cache and the named commits: " + "; ".join(problems))
    bs, as_ = by_session(b), by_session(a)
    if sorted(bs) != sorted(as_) or any(sorted(bs[s]) != sorted(as_[s]) for s in bs):
        raise Refused("the arms ran different sessions or items")
    for s in bs:
        for key in bs[s]:
            rb, ra = bs[s][key].row or {}, as_[s][key].row or {}
            if bs[s][key].source == as_[s][key].source == "row" and rb.get("sampler_seed") != ra.get("sampler_seed"):
                raise Refused(f"{s} {key}: the paired seeds differ")
    bm = {s: {k: strict(v) for k, v in bs[s].items()} for s in bs}
    am = {s: {k: strict(v) for k, v in as_[s].items()} for s in as_}
    sessions = {}
    for s in sorted(bs):
        sessions[s] = dict(role="control" if s == "reload" else "certifying" if s in CERTIFYING else "other",
                           shipped=describe(bs[s]), apc=describe(as_[s]), paired=paired(bm, am, [s]),
                           messages=compare_messages(bs[s], as_[s], workdir, s))
    control = {}
    for role, m in (("shipped", bm), ("apc", am)):
        if all(s in m for s in CONTROL):
            from bench import stats
            items = sorted(set(m["s1"]) & set(m["reload"]))
            res = stats.paired_session_delta({i: {"x": m["reload"][i]} for i in items}, {i: {"x": m["s1"][i]} for i in items},
                                             iters=10000, seed=426) if items else None
            control[role] = None if res is None else dict(
                n_items=res["n_items"], discordant_items=res["discordant_items"], delta=res["delta"], lo=res["lo"],
                hi=res["hi"], what="reload - s1 within the arm (same seed, an independent load)")
    wd = workdir
    return dict(
        schema=SCHEMA, spec="docs/specs/s46-m87-s3-certify.md D 3",
        shipped=dict(out_root=portable(shipped_root, wd), cache="shipped"), apc=dict(out_root=portable(apc_root, wd), cache="apc"),
        models=sorted({k.split("::")[0] for s in bs for k in bs[s]}),
        shape=shapes["apc"],
        identity=dict(equal="every recorded identity field but the cache facts", allowed_differences=allowed,
                      registry_sha256={r: (arm["doc"].get("pinned") or {}).get("registry_sha256")
                                       for r, arm in (("shipped", b), ("apc", a))},
                      registry_diff=REGISTRY_DIFF),
        verdict=decide(bm, am, smoke=bool(b["doc"].get("smoke")), sessions=sorted(bs)),
        certification=certification(sessions),
        sessions=sessions, reload_control=control, message_method=MESSAGE_METHOD, panel=PANEL)


# ---------------------------------------------------------------- CLI
def _pair(text, flag):
    a, sep, b = (text or "").partition(":")
    if not (sep and a and b):
        raise Refused(f"{flag} must be <shipped sha>:<apc sha>")
    return a, b


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bench.m87_s3_tg1", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--shipped", required=True)
    c.add_argument("--apc", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--stack-commit", default=None)
    c.add_argument("--fork-commit", action="append", default=[])
    c.add_argument("--workdir", default=None)
    k = sub.add_parser("check")
    k.add_argument("--root", required=True)
    k.add_argument("--cache", required=True, choices=ROLES)
    k.add_argument("--workdir", default=None)
    a = ap.parse_args(argv)
    workdir = a.workdir or os.environ.get("STACK_WORKDIR")
    try:
        if a.cmd == "check":
            arm = load_arm(a.root, a.cache, workdir)
            bad = arm_problems(arm)
            for line in bad:
                print(f"PROBLEM {line}")
            print(f"{a.cache}: {len(arm['invocations'])} invocations, {len(arm['table'].scored)} scored slots, "
                  f"{len(bad)} problems")
            if bad:
                raise Refused(f"{len(bad)} problem(s); the leg would not count")
            return 0
        out = Path(a.out)
        if out.exists():
            raise Refused(f"{out.name} exists (a record is never overwritten)")
        forks = {}
        for spec in a.fork_commit:
            sub_, sep, pair = spec.partition("=")
            if not sep or sub_ not in SUBMODULES:
                raise Refused(f"--fork-commit must be <{'|'.join(SUBMODULES)}>=<shipped sha>:<apc sha>")
            forks[sub_] = _pair(pair, "--fork-commit")
        stack = _pair(a.stack_commit, "--stack-commit") if a.stack_commit else None
        doc = compare(a.shipped, a.apc, stack=stack, forks=forks, workdir=workdir)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "x") as f:
            f.write(json.dumps(doc, indent=1, sort_keys=True) + "\n")
        print(f"written {out.name}: verdict {doc['verdict']['result']} ({doc['verdict']['why']}); certification "
              f"{doc['certification']['state']}, {len(doc['certification']['open'])} open")
        return 0
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
