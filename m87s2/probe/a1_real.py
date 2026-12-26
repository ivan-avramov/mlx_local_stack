#!/usr/bin/env python
"""M87 stage 2, assumption A1, on real weights.

    Cutting a record to b < n gives the checkpoint the SAME RUN would have stored at
    b, in everything a continuation can observe ... Unused capacity may differ.

Run by the designer, not by the hermetic suite (it loads real weights):

    .venv/bin/python ../probe/a1_real.py --model <path or id> --draft-model <id> \\
        [--kv-quant-scheme turboquant --kv-bits 4] --capacity 4096 --out result.json

What it does, with the repo's own code throughout:

1. loads the target with ``mlx_vlm.utils.load`` and the MTP drafter with
   ``speculative.drafters.load_drafter(kind="mtp")`` + ``validate_drafter_compatibility``;
2. builds a ~3000-token varied text prompt (prose, lists, code, numbers, a table);
3. runs the serial route (``generate.dispatch.stream_generate`` -> ``generate_step``)
   twice: plain greedy decoding, and greedy decoding with the MTP drafter; each run
   writes ``--max-tokens`` (>= 200) tokens and never stops early;
4. during each run takes, at boundaries b reached by prefill (the repo's
   ``prompt_cache_checkpoint`` hook), by decoding and by MTP rounds (after commit /
   rollback), a reference copy of the USED rows only plus a rewind point (the state
   of every non-trimmable leaf, nested ones included);
5. for every b, cuts a copy of the cache at a later n (the live cache at the end of
   the run, floor and capacity included, and the next boundary) back to b with the
   layers' own ``trim`` + the rewind point, compares it with the reference, and
   continues both with the same tokens (a prefill chunk, decode steps, an MTP verify
   block with a partial accept through the real ``_mtp_verify_target``): logits and
   resulting state must be bit-equal;
6. runs the controls: a cut that keeps the LATER recurrent state must be detected by
   the comparison and by the logits; a changed KV row and a changed metadata value
   must be detected by the comparison.

Exit 0 only if every pair holds, every control is detected and every way of
reaching b and of writing rows was exercised (MTP rounds with an accepted and with a
rejected draft included). Exit 1 otherwise. Exit 2 on a usage error.

The harness is ``mlx_vlm/tests/test_m87s2_a1.py`` of the checkout this runs from,
whose ``test_probe_*`` tests run this script's ``main`` on a tiny model.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import sys
import time
from pathlib import Path

HARNESS_NAME = "m87s2_a1_harness"
H = None  # the harness module, loaded by ``harness()``
LAST_STATE = None  # the collected runs of the last ``main`` call (for the tests)


def harness():
    """Load the hermetic file's harness from the mlx_vlm this interpreter imports."""
    global H
    if H is not None:
        return H
    if HARNESS_NAME in sys.modules:
        H = sys.modules[HARNESS_NAME]
        return H
    import mlx_vlm

    path = Path(mlx_vlm.__file__).parent / "tests" / "test_m87s2_a1.py"
    spec = importlib.util.spec_from_file_location(HARNESS_NAME, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[HARNESS_NAME] = module
    spec.loader.exec_module(module)
    H = module
    return H


# ---------------------------------------------------------------------------- prompt
_WORDS = (
    "river stone lantern harbor quiet signal orchard winter copper meadow engine "
    "archive thread compass violet market ladder bridge ember canyon pocket mirror "
    "garden forest ticket marble window voyage silver needle ribbon planet saddle "
    "cobalt feather tunnel island anchor rocket velvet basket prism hollow summit"
).split()
_VERBS = (
    "carries measures follows repairs describes divides gathers releases tests "
    "records compares builds borrows returns explains folds counts opens"
).split()
_NAMES = ("Ada", "Bruno", "Chiara", "Dmitri", "Esi", "Farah", "Goran", "Hana", "Ivo")


def _sentence(rng):
    words = [rng.choice(_WORDS) for _ in range(rng.randint(4, 9))]
    subject = rng.choice(_NAMES)
    verb = rng.choice(_VERBS)
    tail = ", ".join(words[: len(words) // 2]) + " and " + " ".join(words[len(words) // 2 :])
    return f"{subject} {verb} the {tail}."


def _section(rng, i):
    kind = i % 6
    if kind == 0:
        return " ".join(_sentence(rng) for _ in range(rng.randint(4, 7)))
    if kind == 1:
        items = [f"{k + 1}. {_sentence(rng)}" for k in range(rng.randint(3, 6))]
        return "Steps to follow:\n" + "\n".join(items)
    if kind == 2:
        name = rng.choice(_WORDS)
        a, b = rng.randint(2, 99), rng.randint(2, 99)
        return (
            f"```python\ndef {name}_{i}(values, limit={a}):\n"
            f"    total = 0\n    for index, value in enumerate(values):\n"
            f"        if value % {b} == 0 and index < limit:\n"
            f"            total += value * {a}\n    return total\n```"
        )
    if kind == 3:
        rows = [
            f"| {rng.choice(_WORDS)} | {rng.randint(0, 9999)} | {rng.random():.4f} |"
            for _ in range(rng.randint(3, 6))
        ]
        return "| item | count | ratio |\n|---|---|---|\n" + "\n".join(rows)
    if kind == 4:
        fields = ", ".join(
            f'"{rng.choice(_WORDS)}": {rng.randint(-500, 500)}' for _ in range(5)
        )
        return f"Record {i}: {{{fields}}}"
    q = rng.choice(_NAMES)
    return f"Question from {q}: why does the {rng.choice(_WORDS)} {rng.choice(_VERBS)} the {rng.choice(_WORDS)}? Answer: {_sentence(rng)}"


def build_prompt(tokenizer, length, seed=0):
    """A varied text, tokenized and cut to exactly ``length`` tokens."""
    rng = random.Random(seed)
    parts = ["The following notes mix prose, lists, code, tables and records."]
    ids = []
    i = 0
    while len(ids) < length:
        parts += [_section(rng, i) for i in range(i, i + 8)]
        i += 8
        ids = list(tokenizer.encode("\n\n".join(parts)))
        if i > 20000:
            raise RuntimeError("the tokenizer produces too few tokens")
    return [int(t) for t in ids[:length]]


# ----------------------------------------------------------------------------- loads
def load_real(args):
    """(model, processor, drafter_factory) with the repo's own loading code."""
    from mlx_vlm.speculative.drafters import (
        load_drafter,
        validate_drafter_compatibility,
    )
    from mlx_vlm.utils import load

    model, processor = load(args.model)
    draft, kind = load_drafter(args.draft_model, kind="mtp")
    validate_drafter_compatibility(model, draft, kind)
    if kind != "mtp":
        raise SystemExit(f"--draft-model resolved to kind {kind!r}, not 'mtp'")
    # The route resets the drafter at the start of every request; one instance.
    return model, processor, lambda: draft


def _vocab(model):
    """Rows of the target's input embedding table: the bound every continuation
    id is checked against (continuation ids are the run's own tokens). Not a
    config's ``vocab_size``, which can disagree with the table; an id past the
    table is not an error in MLX but a read of whatever memory follows it."""
    import mlx.nn as nn

    for _, module in _lm(model).named_modules():
        if isinstance(module, (nn.Embedding, nn.QuantizedEmbedding)):
            return int(module.weight.shape[0])
    return None


def _lm(model):
    return model.language_model if hasattr(model, "language_model") else model


# -------------------------------------------------------------------------- planning
def prefill_targets(prompt_len, step, *, full):
    """Chunk edges and their neighbours, inside a chunk, KVCache's 256-row
    allocation step from both sides, TurboQuant's 50-row eval cadence, small b and
    the prompt's last row but one."""
    picks = {1, 2, 50, 255, 256, 257, step - 1, step, step + 1, step + step // 3,
             2 * step, prompt_len - 1}
    if not full:
        picks = {1, step + step // 3, prompt_len - 1}
    return sorted(t for t in picks if 0 < t < prompt_len)


def decode_targets(prompt_len, tokens):
    offsets = {prompt_len + 1, prompt_len + 2, prompt_len + 50, prompt_len + tokens // 2,
               prompt_len + tokens - 2, prompt_len + tokens - 1}
    return {o for o in offsets if prompt_len < o}


def spaced_targets(prompt_len, tokens, count=6):
    """MTP yields jump by a round; capture the first yield at or past each mark."""
    marks = sorted({prompt_len + 1 + k * max(1, (tokens - 8) // count) for k in range(count)})

    def wants(offset, captured):
        if offset <= prompt_len:
            return False
        taken = sum(1 for c in captured if c > prompt_len)
        return taken < len(marks) and offset >= marks[taken]

    return wants


# -------------------------------------------------------------------------- the runs
def collect(model, processor, drafter_factory, prompt, args):
    h = harness()
    gen = dict(temperature=0.0, prefill_step_size=args.prefill_step_size,
               kv_prealloc_tokens=args.capacity)
    if args.kv_quant_scheme:
        gen.update(kv_quant_scheme=args.kv_quant_scheme, kv_bits=args.kv_bits,
                   quantized_kv_start=args.quantized_kv_start)
        if args.kv_group_size:
            gen["kv_group_size"] = args.kv_group_size
    if args.draft_block_size:
        block = dict(block_size=args.draft_block_size)
    else:
        block = {}
    runs, timings = {}, {}
    t0 = time.perf_counter()
    runs["decode"] = h.run_and_capture(
        model, processor, prompt,
        prefill_targets=prefill_targets(len(prompt), args.prefill_step_size, full=True),
        yield_targets=decode_targets(len(prompt), args.max_tokens),
        max_tokens=args.max_tokens, used_rows_reference=True, legacy=False, **gen,
    )
    timings["decode_run_s"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    runs["mtp"] = h.run_and_capture(
        model, processor, prompt,
        prefill_targets=prefill_targets(len(prompt), args.prefill_step_size, full=False),
        yield_targets=spaced_targets(len(prompt), args.max_tokens),
        max_tokens=args.max_tokens, used_rows_reference=True, legacy=False,
        drafter=drafter_factory(), **block, **gen,
    )
    timings["mtp_run_s"] = time.perf_counter() - t0
    return {"runs": runs, "timings": timings, "vocab": _vocab(model),
            "model": model, "args": args, "prompt_len": len(prompt)}


def _merge_classes(into, per_class):
    for cls, row in per_class.items():
        out = into.setdefault(cls, {"equal": True, "max_abs_diff": 0.0, "differing": []})
        out["equal"] = out["equal"] and row["equal"]
        out["max_abs_diff"] = max(out["max_abs_diff"], row["max_abs_diff"])
        for path in row["differing"]:
            if path not in out["differing"]:
                out["differing"].append(path)


def _trimmed(summary, cap=20):
    for key in ("content_diffs", "other_diffs", "continuation_diffs", "continuation_state_diffs"):
        rows = summary[key]
        if len(rows) > cap:
            summary[key] = rows[:cap] + [{"truncated": len(rows) - cap}]
    return summary


def evaluate(state):
    """Every pair of every run; the report and the exit code."""
    h = harness()
    model, vocab, args = state["model"], state["vocab"], state["args"]
    report = {"pairs": [], "runs": {}, "per_layer_class": {}, "controls": [],
              "timings": dict(state["timings"])}
    failures, controls_missed = [], []
    reached, written, rounds_all = set(), set(), []
    t0 = time.perf_counter()
    for name, run in state["runs"].items():
        final = h.cache_offset(run.cache)
        offsets = sorted(run.captures)
        sensitive = {offsets[0], max(o for o in offsets if o < final)}
        classes = {}
        for path, leaf in h.iter_leaves(run.cache):
            classes[type(leaf).__name__] = classes.get(type(leaf).__name__, 0) + 1
        rounds_all += run.rounds
        report["runs"][name] = {
            "prompt_tokens": run.prompt_len,
            "generated_tokens": len(run.tokens) - run.prompt_len,
            "final_offset": final,
            "captured_offsets": offsets,
            "captured_how": {str(o): run.captures[o].how for o in offsets},
            "prefill_partition": run.partition,
            "leaf_classes": classes,
            "mtp_rounds": len(run.rounds),
            "mtp_rounds_all_accepted": sum(1 for a, d in run.rounds if a == d),
            "mtp_rounds_partly_accepted": sum(1 for a, d in run.rounds if 0 < a < d),
            "mtp_rounds_none_accepted": sum(1 for a, d in run.rounds if a == 0),
        }
        for b, n in h.standard_pairs(run):
            r = h.evaluate_pair(
                model, run, b, n, vocab=vocab, verify=args.verify_block,
                negative=n == final, sensitivity=n == final and b in sensitive,
                source_live=n == final,
            )
            reached.add(r.b_how)
            written.update(w for w in r.written_by.split("+") if w)
            s = _trimmed(r.summary())
            s["run"] = name
            report["pairs"].append(s)
            _merge_classes(report["per_layer_class"], s["per_layer_class"])
            if not r.holds:
                failures.append({"run": name, "b": b, "n": n})
            if r.negative is not None:
                ok = r.negative["detected_by_comparison"] and r.negative["detected_by_logits"]
                report["controls"].append({"run": name, "b": b, "kind": "keep-later-recurrent",
                                           "detected": ok, **r.negative})
                if not ok:
                    controls_missed.append(("negative", name, b))
            if r.sensitivity is not None:
                ok = r.sensitivity["kv_row_detected"] and r.sensitivity["metadata_detected"]
                report["controls"].append({"run": name, "b": b, "kind": "sensitivity",
                                           "detected": ok, **r.sensitivity})
                if not ok:
                    controls_missed.append(("sensitivity", name, b))
    report["timings"]["evaluate_s"] = time.perf_counter() - t0
    recurrent = any(h._has_recurrent(run.cache) for run in state["runs"].values())
    missing = []
    for way in ("prefill", "decode", "mtp"):
        if way not in reached:
            missing.append(f"no b reached by {way}")
        if way not in written:
            missing.append(f"no rows after b written by {way}")
    if not any(a > 0 for a, d in rounds_all):
        missing.append("no MTP round accepted a draft")
    if not any(a < d for a, d in rounds_all):
        missing.append("no MTP round rejected a draft")
    if recurrent and not any(c["kind"] == "keep-later-recurrent" for c in report["controls"]):
        missing.append("no negative control ran")
    if not any(c["kind"] == "sensitivity" for c in report["controls"]):
        missing.append("no sensitivity control ran")
    pairs = {(p["b"], p["n"]) for p in report["pairs"]}
    report["coverage"] = {
        "b_reached_by": sorted(reached),
        "rows_written_by": sorted(written),
        "b_equals_n_minus_1": any(n - b == 1 for b, n in pairs),
        "smallest_b": min(b for b, _ in pairs) if pairs else None,
        "negative_control": "ran" if recurrent else "not applicable (no recurrent leaf)",
        "missing": missing,
    }
    code = 0 if not failures and not controls_missed and not missing else 1
    report["verdict"] = {
        "a1_holds": not failures,
        "failing_pairs": failures,
        "controls_detected": not controls_missed,
        "controls_missed": controls_missed,
        "coverage_met": not missing,
        "exit_code": code,
    }
    return report, code


# ------------------------------------------------------------------------------ main
def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--model", required=True)
    p.add_argument("--draft-model", required=True)
    p.add_argument("--kv-quant-scheme", default=None, choices=[None, "turboquant", "uniform"])
    p.add_argument("--kv-bits", type=int, default=None)
    p.add_argument("--kv-group-size", type=int, default=None)
    p.add_argument("--quantized-kv-start", type=int, default=0)
    p.add_argument("--capacity", type=int, default=4096,
                   help="the serial route's KV floor (kv_prealloc_tokens)")
    p.add_argument("--prompt-tokens", type=int, default=3000)
    p.add_argument("--max-tokens", type=int, default=200)
    p.add_argument("--prefill-step-size", type=int, default=512)
    p.add_argument("--draft-block-size", type=int, default=None)
    p.add_argument("--verify-block", type=int, default=3)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)
    if args.kv_quant_scheme and not args.kv_bits:
        p.error("--kv-quant-scheme needs --kv-bits")
    if args.max_tokens < 200:
        p.error("--max-tokens must be at least 200")
    need = args.prompt_tokens + args.max_tokens + 16
    if args.capacity < need:
        p.error(f"--capacity {args.capacity} < prompt + tokens + continuation ({need})")
    return args


def main(argv=None, *, load=load_real, prompt_builder=build_prompt):
    global LAST_STATE
    args = parse_args(argv)
    t0 = time.perf_counter()
    model, processor, drafter_factory = load(args)
    load_s = time.perf_counter() - t0
    tokenizer = getattr(processor, "tokenizer", processor)
    prompt = prompt_builder(tokenizer, args.prompt_tokens, args.seed)
    state = collect(model, processor, drafter_factory, prompt, args)
    state["timings"]["load_s"] = load_s
    LAST_STATE = state
    report, code = evaluate(state)
    report["args"] = {k: v for k, v in vars(args).items()}
    Path(args.out).write_text(json.dumps(report, indent=1, default=str))
    v = report["verdict"]
    print(
        f"A1 {'holds' if v['a1_holds'] else 'FAILS'} on {len(report['pairs'])} pairs; "
        f"controls {'detected' if v['controls_detected'] else 'MISSED'}; "
        f"coverage {'met' if v['coverage_met'] else 'INCOMPLETE ' + str(report['coverage']['missing'])}; "
        f"report {args.out}"
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
