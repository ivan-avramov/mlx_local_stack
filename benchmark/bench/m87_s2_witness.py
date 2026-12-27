"""M87 stage 2, Part S (`docs/specs/s45-m87-s2-measure.md` v0.6): the witness of strict identity inside APC.

Loaded into the served model worker by `m87s2_witness_hook/sitecustomize.py` (only `run --arm apc --witness` puts that
directory on PYTHONPATH); in any other process it does nothing. The fork is not changed: once `mlx_vlm.apc_serial` and
`mlx_vlm.generate.dispatch` are imported, the witness wraps

  SerialSlotPool.select / capture / end_request / retire_turn / mark_unfinished / clear, apc_serial.media_items and
  dispatch._prime_cached_prefix_rope_state

checking each one's parameters first (a missing function or another signature raises at import: the worker does not
start). Whenever the pool keeps a state (a new rewind point of any kind; the end a finished turn leaves, a replay's end
included) the witness copies the used rows and every recurrent and metadata value at that boundary out of the live cache,
before the pool's own code cuts, stores or converts it (a decode end before `end_request`, a replay's end as the replay
returns; the cut `retire_turn` makes to the prompt end is compared with the prompt-end copy, bit for bit, a `cut` entry),
with the A1 harness (`mlx_vlm/tests/test_m87s2_a1.py` of the served fork, its part above `import pytest`), into host
memory (outside MLX's allocator, so the pool's accounting does not see it). Copies are keyed by the boundary, the
request's tokens below it, the media read below it (the witness's own digest of the processor's arrays, never the pool's)
and the request's salt; a copy no record can use any more is freed after every request.

When the pool hands a request its start (`live`, `apc`, `copy`; cut or not) the witness, before the first new token,
compares a used-rows copy of the handed cache with its copy for that boundary and those tokens (used rows, recurrent
state, metadata, bit for bit; several copies for one key must all be equal to each other, since which one is the source's
cannot be told), then continues a copy of each with the same tokens (a chunk of the request's own next
text tokens, 16 greedy steps, one verify block with a partial accept): logits and end state must be bit-equal. The
handed cache is only read; the model's position state and MLX's random state are put back. Known positives run on copies
of small restores: the later recurrent state kept at the boundary, one changed KV row, one changed metadata value.

Every event is one stderr line (the worker log): `SABLE_M87S2_WITNESS {json}`. An exception inside the witness is a
`fault` entry (a harness fault of that request), never a changed answer: the wrapped call always runs as it would.
"""
from __future__ import annotations

import bisect
import functools
import hashlib
import importlib.abc
import importlib.util
import inspect
import json
import sys
import time
import traceback
import types
import weakref
from array import array
from pathlib import Path

PREFIX = "SABLE_M87S2_WITNESS "
SELF_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
HARNESS_NAME = "m87s2_a1_harness_witness"
HARNESS_CUT = "\nimport pytest"
CHUNK, STEPS, VERIFY = 64, 16, 3
POSITIVE_MAX = 16384               # known positives run on restores up to this boundary (small copies)
WAYS = ("live", "live_cut", "apc", "copy", "after_replay", "after_cancel", "after_medium")
POSITIVES = ("later_recurrent", "kv_row", "metadata")
# Processor outputs that describe the text, not a medium (the witness's own list): left out of its media digest.
STRUCTURE = frozenset("input_ids attention_mask mask token_type_ids mm_token_type_ids images_seq_mask position_ids "
                      "rope_deltas".split())
PLACEHOLDERS = ("image_token_id", "image_token_index", "video_token_id", "video_token_index", "video_context_token_id",
                "audio_token_id", "audio_token_index", "audio_out_token_id", "sound_context_token_id")
# what the witness reads of each wrapped function: (parameter names, "prefix" = the leading positional ones in order)
POOL_API = {"select": (("tokens", "extra_hash", "report", "request_id", "media"), False),
            "capture": (("boundary", "prompt_cache", "kind"), True), "end_request": (("completed",), True),
            "retire_turn": (("cache", "ids", "boundary", "canonical_ids"), True), "mark_unfinished": ((), True),
            "clear": (("reason",), False)}
MODULE_API = {"mlx_vlm.apc_serial": {"media_items": ("config", "ids", "inputs")},
              "mlx_vlm.generate.dispatch": {"_prime_cached_prefix_rope_state": ("model", "full_input_ids", "mask")}}
HARNESS_API = ("clone_cache", "clone_tree", "observe", "compare", "content", "iter_leaves", "leaf_kind",
               "compare_continuations", "Continuation", "perturb_kv_row", "perturb_metadata", "_lm_of", "_arrays")


class WitnessError(RuntimeError):
    pass


def emit(entry: dict) -> None:
    sys.stderr.write(PREFIX + json.dumps(entry, sort_keys=True, default=str) + "\n")
    sys.stderr.flush()


def check_api(fn, names, prefix: bool, where: str) -> inspect.Signature:
    if not callable(fn):
        raise WitnessError(f"{where} is missing")
    sig = inspect.signature(fn)
    params = [p for p in sig.parameters if p != "self"]
    if (params[: len(names)] != list(names)) if prefix else [n for n in names if n not in params]:
        raise WitnessError(f"{where}{tuple(params)} is not the signature the witness reads ({names})")
    return sig


# ----------------------------------------------------------------------------------------------------- keys and copies
def tokhash(tokens, b: int) -> str:
    return hashlib.sha256(array("q", map(int, tokens[:b])).tobytes()).hexdigest()[:32]


def prefix_hashes(tokens, bounds) -> dict:
    out, h, prev = {}, hashlib.sha256(), 0
    for b in sorted(bounds):
        h.update(array("q", map(int, tokens[prev:b])).tobytes())
        prev, out[b] = b, h.copy().hexdigest()[:32]
    return out


def _payload(value):
    """The bytes of a processor output (arrays by dtype, shape and bits); None for nothing."""
    import numpy as np
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        parts = [_payload(v) for v in value]
        return b"[" + b",".join(p or b"-" for p in parts) + b"]" if value else None
    if isinstance(value, (bool, int, float, str)):
        return repr(value).encode()
    if hasattr(value, "shape") and hasattr(value, "dtype"):
        a = _np(value)
        return f"{a.dtype}{tuple(a.shape)}".encode() + np.ascontiguousarray(a).tobytes()
    return type(value).__name__.encode()


def _np(a):
    import numpy as np
    mx = sys.modules.get("mlx.core")
    if mx is not None and isinstance(a, mx.array):
        return np.array(a.view(mx.uint16)) if a.dtype == mx.bfloat16 else np.array(a)
    return np.asarray(a)


def media_info(config, ids, inputs) -> dict:
    ph = {int(v) for v in (getattr(config, n, None) for n in PLACEHOLDERS) if isinstance(v, int)}
    pos = [i for i, t in enumerate(ids) if int(t) in ph]
    h, names = hashlib.sha256(), []
    for name in sorted(inputs or {}):
        b = None if name in STRUCTURE else _payload(inputs[name])
        if b is not None:
            names.append(name)
            h.update(name.encode() + b"\0" + b)
    return {"n": len(ids), "tokens": tokhash(ids, len(ids)), "placeholders": sorted(ph), "positions": pos,
            "digest": h.hexdigest()[:32] if names else None, "names": names}


def media_key(info, tokens, b: int):
    """What the model read for media below b: "none"; the request's whole media digest when every placeholder lies
    below b (a part that is read holds no medium); None (no key) when media lie on both sides or are unknown."""
    if info is None:
        return None
    pos = info["positions"]
    if not pos or pos[0] >= b:
        return "none"
    if pos[-1] < b:
        return info["digest"] or "placeholders-without-media"
    return None


class Host:
    """An array copied to host memory (bf16 by its bits)."""
    __slots__ = ("a", "dtype")

    def __init__(self, a):
        self.a, self.dtype = _np(a), a.dtype


_SAME = object()


def walk(obj, fn, memo=None):
    """`obj` rebuilt with `fn` applied to its leaves (containers and objects new, as the harness's `clone_tree`)."""
    memo = {} if memo is None else memo
    hit = memo.get(id(obj))
    if hit is not None and hit[0] is obj:
        return hit[1]
    out = fn(obj)
    if out is _SAME:
        if isinstance(obj, tuple) and hasattr(obj, "_fields"):
            out = type(obj)(*(walk(o, fn, memo) for o in obj))
        elif isinstance(obj, (tuple, list)):
            out = type(obj)(walk(o, fn, memo) for o in obj)
        elif isinstance(obj, dict):
            out = {k: walk(v, fn, memo) for k, v in obj.items()}
        elif hasattr(obj, "__dict__") and not isinstance(obj, type) and not callable(obj):
            out = type(obj).__new__(type(obj))
            memo[id(obj)] = (obj, out)
            out.__dict__.update({k: walk(v, fn, memo) for k, v in vars(obj).items()})
            return out
        else:
            out = obj
    memo[id(obj)] = (obj, out)
    return out


def to_host(obj):
    import mlx.core as mx
    return walk(obj, lambda o: Host(o) if isinstance(o, mx.array) else _SAME)


def to_device(obj):
    import mlx.core as mx

    def back(o):
        if not isinstance(o, Host):
            return _SAME
        return mx.array(o.a).view(o.dtype) if o.dtype == mx.bfloat16 else mx.array(o.a)
    out = walk(obj, back)
    mx.eval(_arrays_of(out))
    return out


def _arrays_of(obj) -> list:
    import mlx.core as mx
    found = []
    walk(obj, lambda o: found.append(o) or o if isinstance(o, mx.array) else _SAME)
    return found


def host_bytes(obj) -> int:
    n = []
    walk(obj, lambda o: n.append(o.a.nbytes) or o if isinstance(o, Host) else _SAME)
    return sum(n)


class Copy:
    """`flaw`: the differences of the state this copy was computed from (a retire cut that differed from its
    prompt-end copy); a restore from a flawed copy is never equal."""
    __slots__ = ("tree", "nbytes", "writer", "how", "segments", "flaw")

    def __init__(self, tree, writer, how, segments, flaw=None):
        self.tree, self.nbytes, self.writer, self.how, self.segments = tree, host_bytes(tree), writer, how, segments
        self.flaw = flaw


def written_by(segments, lo: int, hi: int) -> list:
    out = []
    for how, a, b in segments:
        if b > lo and a < hi and how not in out:
            out.append(how)
    return out


def written_by_copies(found, n: int) -> tuple:
    """Stage 3 (Sol 11): which matching copy the pool restored cannot be told, so the writers of rows [0, n) are the
    union of what every matching copy says (in first-seen order); ambiguous when several copies match."""
    out = []
    for c in found:
        for how in written_by(c.segments, 0, n):
            if how not in out:
                out.append(how)
    return out, len(found) > 1


class Req:
    def __init__(self, rid, tokens, extra, media):
        self.rid, self.tokens, self.extra, self.media = rid, list(tokens), extra, media
        self.start, self.base, self.unfinished, self.retired = 0, [], False, None
        self.copies, self.copy_bytes, self.copy_s = 0, 0, 0.0

    def key(self, b: int, tokens=None):
        return b, tokhash(self.tokens if tokens is None else tokens, b), media_key(self.media, self.tokens, b), self.extra

    def segments(self, end: int, how: str = "prefill") -> list:
        return self.base + ([(how, self.start, end)] if end > self.start else [])


# --------------------------------------------------------------------------------------------------------- the witness
class Witness:
    def __init__(self):
        self.copies: dict = {}            # (b, tokhash, media key, salt) -> [Copy], oldest first
        self.req = None
        self.media = None
        self.model = None
        self.fired = {p: False for p in POSITIVES}
        self.H = None
        self.harness_sha256 = None
        self.originals = []

    # ---- the harness
    def harness(self):
        if self.H is None:
            import mlx_vlm
            path = Path(mlx_vlm.__file__).parent / "tests" / "test_m87s2_a1.py"
            src = path.read_text()
            cut = src.find(HARNESS_CUT)
            if cut < 0:
                raise WitnessError(f"{path.name}: no `import pytest` line below the harness")
            mod = types.ModuleType(HARNESS_NAME)
            mod.__file__ = str(path)
            sys.modules[HARNESS_NAME] = mod
            exec(compile(src[:cut], str(path), "exec"), mod.__dict__)
            missing = [n for n in HARNESS_API if not hasattr(mod, n)]
            if missing:
                raise WitnessError(f"the A1 harness lacks {missing}")
            self.H, self.harness_sha256 = mod, hashlib.sha256(src.encode()).hexdigest()
        return self.H

    def base(self, rid, event) -> dict:
        import os
        return {"request": rid, "event": event, "pid": os.getpid(), "witness_sha256": SELF_SHA256,
                "harness_sha256": self.harness_sha256}

    def fault(self, where: str, error: BaseException) -> None:
        rid = self.req.rid if self.req is not None else None
        tb = traceback.extract_tb(error.__traceback__)[-1:]
        at = f" at {Path(tb[0].filename).name}:{tb[0].lineno}" if tb else ""
        emit({**self.base(rid, "fault"), "fault": f"{where}: {type(error).__name__}: {error}{at}"[:600]})

    # ---- copies
    def take(self, req, key, cache, how, segments, flaw=None) -> None:
        if key[2] is None:              # media on both sides of the boundary: no key (a restore there finds none)
            emit({**self.base(req.rid, "unkeyed"), "boundary": key[0]})
            return
        t0 = time.perf_counter()
        H = self.harness()
        tree = [to_host(H.clone_cache([layer], used_rows_only=True)[0]) for layer in cache]
        cp = Copy(tree, req, how, segments, flaw)
        self.copies.setdefault(key, []).append(cp)
        req.copies += 1
        req.copy_bytes += cp.nbytes
        req.copy_s += time.perf_counter() - t0

    def sweep(self, pool) -> None:
        live = set()
        for r in pool.records:
            if r.layers is None:
                continue
            toks = r.tokens
            bounds = {b for b in r.points if b <= len(toks)} | {r.boundary}
            live |= {(b, h, r.extra_hash) for b, h in prefix_hashes(toks, bounds).items()}
        for k in [k for k in self.copies if (k[0], k[1], k[3]) not in live]:
            del self.copies[k]

    def held(self) -> dict:
        return {"held_copies": sum(len(v) for v in self.copies.values()),
                "held_bytes": sum(c.nbytes for v in self.copies.values() for c in v)}

    # ---- the check of a restore
    def check(self, req, route, n, handed, source, kinds) -> dict:
        t0 = time.perf_counter()
        H = self.harness()
        key = req.key(n)
        found = self.copies.get(key) or []
        row = {"route": route, "boundary": n, "retained_before": source and source[0], "kinds": kinds,
               "media": key[2]}
        cut = source is not None and n < source[0]
        if not found:
            other = sum(len(v) for k, v in self.copies.items() if (k[0], k[1], k[3]) == (key[0], key[1], key[3]))
            row.update(equal=False, missing=True, other_media_copies=other,
                       reason="media on both sides of the boundary" if key[2] is None else "no copy for this boundary")
            return {**row, "witness_s": round(time.perf_counter() - t0, 3)}
        if source is not None:          # how the source's rows (n, its retained end] had been written
            at = (source[0], tokhash(source[1], source[0]), req.extra)
            ends = [c for k, v in self.copies.items() if (k[0], k[1], k[3]) == at for c in v]
            row["rows_after_written_by"] = written_by(ends[-1].segments, n, source[0]) if ends else None
        model = self.model() if isinstance(self.model, weakref.ref) else self.model
        if model is None:
            raise WitnessError("no model seen for this restore (the rope priming was not called)")
        C = H.clone_cache(handed, used_rows_only=True)          # the handed cache itself is only read
        obs = H.observe(C)
        # Several copies for one key: which one is the source's cannot be told, so all must be equal to each other.
        cp = found[-1]
        ref = H.observe(to_device(cp.tree))
        apart = sum(1 for c in found[:-1] if H.content(H.compare(ref, H.observe(to_device(c.tree)))))
        diffs = list(H.content(H.compare(obs, ref)))
        flaws = [d for c in found for d in (c.flaw or [])]
        row.update(equal_state=not diffs and not apart and not flaws,
                   state_diffs=([_diff(d) for d in diffs[:4]] + flaws)[:4], copies_equal=not apart,
                   writer=cp.writer.rid, copy_how=cp.how, copies_for_key=len(found))
        row["rows_below_written_by"], row["written_by_ambiguous"] = written_by_copies(found, n)
        if apart:
            row["reason"] = f"{apart} of the {len(found)} copies for this key differ from the newest: the source's " \
                            f"cannot be told"
        elif flaws:
            row["reason"] = "the copy was written from a cut that differed from its prompt-end copy"
        req.base = [(h, a, min(b, n)) for h, a, b in cp.segments if a < n]     # this request's rows below its start
        W0 = to_device(cp.tree)
        chunk = self.chunk(req, n)
        positives, later = {}, None
        if n <= POSITIVE_MAX and not all(self.fired.values()):
            positives, later = self.positives(H, C, obs_w=H.observe(W0), n=n)
        verify = VERIFY if callable(getattr(H._lm_of(model), "speculative_logits_from_hidden", None)) else 0
        wc, wcache, used = self.cont(H, model, W0, chunk, verify)
        cc, _, _ = self.cont(H, model, C, chunk, verify, forced=used)
        cd, sd, worst = H.compare_continuations(cc, wc)
        sd = H.content(sd)
        if later is not None:
            positives["later_recurrent"] = self.later_positive(H, model, later, wcache, cp, chunk)
        for k, v in positives.items():
            self.fired[k] = self.fired[k] or v is True
        ways = {"live": route == "live" and not cut, "live_cut": route == "live" and cut, "apc": route == "apc",
                "copy": route == "copy", "after_replay": "replay" in row["rows_below_written_by"],
                "after_cancel": bool(cp.writer.unfinished), "after_medium": key[2] != "none"}
        row.update(equal_continuation=not cd and not sd, continuation_diffs=[_diff(d) for d in (cd + sd)[:4]],
                   max_logit_diff=worst, verify_block=verify, chunk_tokens=len(chunk), steps=STEPS,
                   positives=positives, ways=[w for w in WAYS if ways[w]])
        row["equal"] = row["equal_state"] and row["equal_continuation"]
        return {**row, "witness_s": round(time.perf_counter() - t0, 3)}

    def chunk(self, req, n) -> list:
        """The request's own next text tokens after n (up to CHUNK, never a media placeholder)."""
        pos = (req.media or {}).get("positions") or []
        i = bisect.bisect_left(pos, n)
        end = min(n + CHUNK, pos[i] if i < len(pos) else len(req.tokens), len(req.tokens))
        return [int(t) for t in req.tokens[n:end]] or [int(req.tokens[n - 1])]

    def cont(self, H, model, cache, chunk, verify, forced=None, steps=STEPS):
        """The harness's `continue_cache` with greedy steps (`forced`: the other side's tokens, so both read the same)."""
        import mlx.core as mx
        lm, saved = H._lm_of(model), save_state(model)
        outputs, used = [], []
        try:
            def logits(ids):
                out = lm(mx.array([list(ids)], dtype=mx.int32), cache=cache)
                out = getattr(out, "logits", out)
                mx.eval(out)
                return out

            last = logits(chunk)
            outputs.append(("chunk", last))

            def pick(i):
                return forced[i] if forced is not None else int(mx.argmax(last[0, -1]).item())
            for i in range(steps):
                used.append(pick(i))
                last = logits([used[-1]])
                outputs.append((f"step{i}", last))
            if verify > 1:
                from mlx_vlm.speculative.mtp import _mtp_verify_target
                used.append(pick(steps))
                drafts = [chunk[i % len(chunk)] for i in range(verify)]
                block = mx.array([[used[-1]] + drafts[: verify - 1]], dtype=mx.int32)
                r = _mtp_verify_target(lm, block, cache, lambda x: mx.argmax(x, axis=-1), sample_target_tokens=False)
                mx.eval(r.hidden)
                outputs.append(("verify.hidden", r.hidden))
                r.commit(lm, cache, 1, verify)          # one draft accepted, the rest rolled back
                outputs.append(("after-verify", logits([drafts[verify - 1]])))
            mx.eval(H._arrays(cache))
        finally:
            restore_state(saved)
        return H.Continuation(outputs, H.observe(cache)), cache, used

    def positives(self, H, C, obs_w, n):
        out = {}
        if not self.fired["kv_row"]:
            x = H.clone_cache(C)
            H.perturb_kv_row(x, n - 1)
            out["kv_row"] = bool(H.content(H.compare(H.observe(x), obs_w)))
        if not self.fired["metadata"]:
            x = H.clone_cache(C)
            H.perturb_metadata(x)
            out["metadata"] = bool(H.content(H.compare(H.observe(x), obs_w)))
        later = None
        if not self.fired["later_recurrent"]:
            if any(H.leaf_kind(leaf) == "recurrent" for _, leaf in H.iter_leaves(C)):
                later = H.clone_cache(C)
            else:
                out["later_recurrent"] = "n/a"
        return out, later

    def later_positive(self, H, model, x, continued, cp, chunk) -> bool:
        """The KV rows at the boundary with the recurrent state of a later one (the continued copy): the comparison
        and the logits must both see it."""
        after = dict(H.iter_leaves(continued))
        for path, leaf in H.iter_leaves(x):
            if H.leaf_kind(leaf) == "recurrent":
                leaf.__dict__.clear()
                leaf.__dict__.update(H.clone_tree(dict(vars(after[path]))))
        w0 = to_device(cp.tree)
        seen = bool(H.content(H.compare(H.observe(x), H.observe(w0))))
        a, _, used = self.cont(H, model, w0, chunk, 0, steps=2)
        b, _, _ = self.cont(H, model, x, chunk, 0, forced=used, steps=2)
        return seen and bool(H.compare_continuations(b, a)[0])

    # ---- the wrapped calls
    def on_select(self, pool, bound, result, routes, snap) -> None:
        rid = bound.get("request_id")
        req = self.req
        cache, n = result if isinstance(result, tuple) and len(result) == 2 else (None, 0)
        lease = getattr(pool, "lease", None)
        route = routes[-1] if routes else getattr(lease, "route", None)
        entry = {**self.base(rid, "select"), "route": route, "boundary": n, "tokens": len(req.tokens)}
        req.start = int(n or 0)
        if cache is not None and n:
            slot = getattr(lease, "slot", None)
            # the source: the leased record itself (own / move), else the one whose recency the copy renewed
            s = snap.get(id(slot)) or next((v for v in snap.values() if v[0].last_used != v[2]), None)
            point = getattr(slot, "points", {}).get(n)
            kinds = sorted(getattr(point, "kinds", ()) or ())
            entry["check"] = self.check(req, route, n, cache, None if s is None else (s[1], s[3]), kinds)
        entry.update(self.held())
        emit(entry)

    def take_end(self, req, toks, layers) -> None:
        """The end a finished turn leaves, copied from the live cache before `end_request` stores it (a replay's end
        was copied when the replay returned: not again)."""
        B = len(toks)
        key = (B, tokhash(toks, B), media_key(req.media, req.tokens, B), req.extra)
        if any(c.writer is req for c in self.copies.get(key) or []):
            return
        rb = req.retired
        if rb is not None and rb[1] is not None:
            segs = req.segments(rb[0]) + ([("replay", rb[0], B)] if B > rb[0] else [])
        else:
            p = len(req.tokens)
            segs = req.segments(min(B, p)) + ([("decode", p, B)] if B > p else [])
        self.take(req, key, layers, "replay" if rb and rb[1] and B > rb[0] else "end", segs)

    def check_cut(self, req, b, cache, where) -> list:
        """The cut `retire_turn` makes to the prompt end against every copy for that key (the prompt-end copy of the
        same request among them), bit for bit: the differences ([] when equal), also one `cut` entry."""
        t0 = time.perf_counter()
        H = self.harness()
        found = self.copies.get(req.key(b)) or []
        entry = {**self.base(req.rid, "cut"), "where": where, "boundary": b, "copies_for_key": len(found)}
        if not found:
            flaw = [{"path": "", "field": "copy", "detail": "no prompt-end copy for this cut", "max_abs": None}]
            entry["missing"] = True
        else:
            obs, flaw = H.observe(H.clone_cache(cache, used_rows_only=True)), []
            for c in found:
                flaw += [_diff(d) for d in H.content(H.compare(obs, H.observe(to_device(c.tree))))]
        emit({**entry, "equal": not flaw, "diffs": flaw[:4], "witness_s": round(time.perf_counter() - t0, 3)})
        return flaw

    def on_end(self, pool, slot, completed) -> None:
        req, self.req = self.req, None
        if req is not None:
            req.unfinished |= not completed
            if slot is not None and slot in pool.records and slot.layers is not None:
                B, toks = slot.boundary, slot.tokens
                label = self.label(req, B)
                if label is not None and tuple(label) != tuple(toks[: len(label)]):
                    emit({**self.base(req.rid, "label"), "equal": False, "boundary": B})
            emit({**self.base(req.rid, "end"), "unfinished": req.unfinished, "copies": req.copies,
                  "copy_bytes": req.copy_bytes, "copy_s": round(req.copy_s, 3)})
        self.sweep(pool)

    def label(self, req, B):
        """The tokens the record must hold, where the witness knows them: the request's own below its prompt, plus a
        replay's canonical ids."""
        rb = req.retired
        if rb is not None and rb[1] is not None and rb[2] is not None:
            return list(req.tokens[: rb[0]]) + list(rb[2]) if B == rb[1] else None
        return list(req.tokens[:B]) if B <= len(req.tokens) else None


W = Witness()


def _diff(d) -> dict:
    return {"path": d.path, "field": d.field, "detail": d.detail, "max_abs": d.max_abs}


def _posname(k) -> bool:
    return isinstance(k, str) and k.startswith("_") and ("rope" in k or "position" in k)


def save_state(model):
    """The model's position state (both of an MLX module's stores) and MLX's random state, exactly."""
    import mlx.core as mx
    lm = getattr(model, "language_model", None)
    objs = {id(o): o for o in (model, lm, getattr(lm, "model", None)) if o is not None}.values()
    snap = []
    for o in objs:
        inst = getattr(o, "__dict__", {})
        items = dict.items(o) if isinstance(o, dict) else ()
        snap.append((o, {k: v for k, v in inst.items() if _posname(k)}, {k: v for k, v in items if _posname(k)}))
    rnd = list(mx.random.state)          # a list, or (mlx 0.32) a read-only `_RandomState` of one key array
    mx.eval(rnd)
    return snap, rnd


def restore_state(saved) -> None:
    import mlx.core as mx
    snap, rnd = saved
    for o, inst0, items0 in snap:
        inst = o.__dict__
        for k in [k for k in inst if _posname(k) and k not in inst0]:
            del inst[k]
        inst.update(inst0)
        if isinstance(o, dict):
            for k in [k for k in o if _posname(k) and k not in items0]:
                dict.__delitem__(o, k)
            for k, v in items0.items():
                dict.__setitem__(o, k, v)
    state = mx.random.state
    if isinstance(state, list):
        state[:] = rnd
    else:
        # read-only: the key [hi, lo] (uint32) is what `seed(hi << 32 | lo)` sets; checked, never assumed
        if len(rnd) != 1 or tuple(rnd[0].shape) != (2,) or rnd[0].dtype != mx.uint32:
            raise WitnessError(f"MLX's random state is not one uint32 key of two words: {rnd!r:.200}")
        hi, lo = (int(v) for v in rnd[0].tolist())
        mx.random.seed((hi << 32) | lo)
        if len(mx.random.state) != 1 or not bool(mx.array_equal(mx.random.state[0], rnd[0])):
            raise WitnessError("MLX's random state could not be put back")


# ------------------------------------------------------------------------------------------------------------ wrapping
def _guard(where):
    """Run the witness's part; an exception is a fault entry, never the wrapped call's."""
    def deco(fn):
        @functools.wraps(fn)
        def run(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as e:  # noqa: BLE001
                W.fault(where, e)
                return None
        return run
    return deco


def wrap_pool(mod) -> None:
    cls = getattr(mod, "SerialSlotPool", None)
    if cls is None:
        raise WitnessError("mlx_vlm.apc_serial.SerialSlotPool is missing")
    sigs = {n: check_api(getattr(cls, n, None), names, prefix, f"SerialSlotPool.{n}")
            for n, (names, prefix) in POOL_API.items()}
    for n, names in MODULE_API["mlx_vlm.apc_serial"].items():
        check_api(getattr(mod, n, None), names, True, f"apc_serial.{n}")

    def bind(name, self, a, k):
        return sigs[name].bind(self, *a, **k).arguments

    @_guard("select (before)")
    def before_select(self, a, k):
        W.req = W.model = None
        b = bind("select", self, a, k)
        media, tokens = W.media, b["tokens"]
        if media is None or media["n"] != len(tokens) or media["tokens"] != tokhash(tokens, len(tokens)):
            media = None                 # not this request's: media below a boundary then have no key
        W.req = Req(b.get("request_id"), tokens, b["extra_hash"], media)
        # every record before routing: (record, boundary, recency, tokens) -- the restore's source and its retained end
        return b, {id(r): (r, r.boundary, r.last_used, r.tokens) for r in self.records if r.layers is not None}

    def select(self, *a, **k):
        routes, pre = [], before_select(self, a, k)
        report = k.get("report")
        if pre is not None and callable(report):
            def spy(*ra, **rk):
                routes.append(ra[0] if ra else rk.get("route"))
                return report(*ra, **rk)
            k = {**k, "report": spy}
        result = real["select"](self, *a, **k)
        if pre is not None:
            _guard("select")(lambda: W.on_select(self, pre[0], result, routes, pre[1]))()
        return result

    def capture(self, *a, **k):
        pre = _guard("capture (before)")(lambda: _capture_pre(self, bind("capture", self, a, k)))()
        out = real["capture"](self, *a, **k)
        if out and pre is not None and pre[0] is not None and pre[2] is None \
                and pre[0].points.get(pre[1]) is not None and W.req is not None:
            _guard("capture")(lambda: W.take(W.req, W.req.key(pre[1]), pre[3], "prefill", W.req.segments(pre[1])))()
        return out

    def _capture_pre(self, b):
        slot = getattr(getattr(self, "lease", None), "slot", None)
        boundary = int(b["boundary"])
        return slot, boundary, None if slot is None else slot.points.get(boundary), b["prompt_cache"]

    def _end_pre(self, b):
        lease = getattr(self, "lease", None)
        slot, completed = getattr(lease, "slot", None), bool(b["completed"])
        # a finished turn's end, from the live cache before the pool stores (cuts, compacts) it; one the pool does
        # not store as it is is never used (no record holds its key) and swept
        if completed and W.req is not None and slot is not None and getattr(lease, "written", False) \
                and getattr(lease, "uncached", None) is None and not getattr(lease, "unfinished", False):
            state = slot.state
            layers = state.cache if state.cache is not None else getattr(lease, "cache", None)
            toks = list(state.token_ids or ())
            if layers is not None and toks:
                W.take_end(W.req, toks, layers)
        return slot, completed

    def end_request(self, *a, **k):
        pre = _guard("end_request (before)")(lambda: _end_pre(self, bind("end_request", self, a, k)))()
        out = real["end_request"](self, *a, **k)
        if pre is not None:
            _guard("end_request")(lambda: W.on_end(self, pre[0], bool(pre[1])))()
        return out

    def _replay(prefill, b):
        """`canonical_prefill` as retire_turn calls it, on the cache it has just cut: the cut is checked against the
        prompt-end copy first; the replay's end is copied as soon as the replay returns."""
        boundary, cache = int(b["boundary"]), b["cache"]

        @functools.wraps(prefill)
        def replay(ids, *ra, **rk):
            req = W.req
            flaw = _guard("retire_turn (cut)")(lambda: W.check_cut(req, boundary, cache, "before the replay"))() \
                if req is not None else None
            out = prefill(ids, *ra, **rk)

            @_guard("retire_turn (replay end)")
            def copy_end():
                if req is None:
                    return
                toks = [int(t) for t in b["ids"][:boundary]] + [int(t) for t in ids]
                B = len(toks)
                key = (B, tokhash(toks, B), media_key(req.media, req.tokens, B), req.extra)
                W.take(req, key, cache, "replay", req.segments(boundary) + [("replay", boundary, B)], flaw or None)
            copy_end()
            return out
        return replay

    def retire_turn(self, *a, **k):
        b0 = _guard("retire_turn (before)")(lambda: bind("retire_turn", self, a, k))()
        if b0 is not None and callable(k.get("canonical_prefill")):
            k = {**k, "canonical_prefill": _replay(k["canonical_prefill"], b0)}
        out = real["retire_turn"](self, *a, **k)

        @_guard("retire_turn")
        def note():
            b = bind("retire_turn", self, a, k)
            if W.req is not None:
                boundary = int(b["boundary"])
                W.req.retired = (boundary, out, [int(t) for t in b.get("canonical_ids") or ()] or None)
                if out is not None and int(out) == boundary:       # stored at the prompt end: the cut itself
                    W.check_cut(W.req, boundary, b["cache"], "the stored prompt end")
        note()
        return out

    def mark_unfinished(self, *a, **k):
        if W.req is not None:
            W.req.unfinished = True
        return real["mark_unfinished"](self, *a, **k)

    def clear(self, *a, **k):
        out = real["clear"](self, *a, **k)
        _guard("clear")(lambda: (W.sweep(self), emit({**W.base(None, "clear"), **W.held()})))()
        return out

    def media_items(*a, **k):
        out = real["media_items"](*a, **k)

        @_guard("media_items")
        def note():
            b = inspect.signature(real["media_items"]).bind(*a, **k).arguments
            W.media = media_info(b["config"], b["ids"], b["inputs"])
        note()
        return out

    real = {n: getattr(cls, n) for n in POOL_API} | {"media_items": mod.media_items}
    for n, fn in (("select", select), ("capture", capture), ("end_request", end_request),
                  ("retire_turn", retire_turn), ("mark_unfinished", mark_unfinished), ("clear", clear)):
        W.originals.append((cls, n, real[n]))
        setattr(cls, n, functools.wraps(real[n])(fn))
    W.originals.append((mod, "media_items", real["media_items"]))
    mod.media_items = functools.wraps(real["media_items"])(media_items)


def wrap_dispatch(mod) -> None:
    name = "_prime_cached_prefix_rope_state"
    real = getattr(mod, name, None)
    check_api(real, MODULE_API["mlx_vlm.generate.dispatch"][name], True, f"dispatch.{name}")

    @functools.wraps(real)
    def prime(model, *a, **k):
        try:
            W.model = weakref.ref(model)
        except TypeError:
            W.model = model
        return real(model, *a, **k)
    W.originals.append((mod, name, real))
    setattr(mod, name, prime)


HOOKS = {"mlx_vlm.apc_serial": wrap_pool, "mlx_vlm.generate.dispatch": wrap_dispatch}


def install() -> None:
    """Wrap now (the modules imported already): the tests' way in."""
    import importlib
    for name, hook in HOOKS.items():
        hook(importlib.import_module(name))


def uninstall() -> None:
    while W.originals:
        owner, name, fn = W.originals.pop()
        setattr(owner, name, fn)
    W.__init__()


class _After(importlib.abc.MetaPathFinder):
    """Runs a hook right after its module has executed (the start-up path: nothing is imported early)."""

    def __init__(self, hooks):
        self.hooks = dict(hooks)

    def find_spec(self, name, path, target=None):
        hook = self.hooks.get(name)
        if hook is None:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is not None and spec.loader is not None:
                real = spec.loader.exec_module

                def exec_module(module, real=real, name=name):
                    real(module)
                    self.hooks.pop(name, None)
                    hook(module)
                spec.loader.exec_module = exec_module
                return spec
        return None


def arm() -> None:
    """The start-up hook's entry (the model worker only): wrap each module once it is imported."""
    pending = {n: h for n, h in HOOKS.items() if n not in sys.modules}
    for n, h in HOOKS.items():
        if n in sys.modules:
            h(sys.modules[n])
    if pending:
        sys.meta_path.insert(0, _After(pending))
    emit({"request": None, "event": "armed", "pid": __import__("os").getpid(), "witness_sha256": SELF_SHA256})
