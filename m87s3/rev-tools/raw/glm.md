Based on my review of both candidates (the served diff's `m87_s3_speed.py`, `r1_identity.py`, `m87_s2_served.py` and the tg1 diff's `m87_s3_tg1.py`, `chain_ops.py`, `chain_core.py`), the fork source (`generation.py`, `app.py`, `dispatch.py`, `apc_serial.py`), and the two check reports, here are my findings beyond the known F1–F11 (served) and F1–F5 (tg1).

---

## Finding S12 — `speed_report` does not check that APC settings (or the registry) are the same across blocks

**Location:** `benchmark/bench/m87_s3_speed.py` `report` (around `:1051`–`:1058`) and `speed_report` (around `:710`–`:735`).

**Severity:** major.

**Evidence:** confirmed. `report` refuses records that differ in `inputs_sha256`, `instrument_sha256`, `model`, or submodule `pins`, but never compares `args` (which holds `apc_max_hot`, `apc_memory_limit_gb`, `session_max`, `apc_env`) or `registry_sha256` across records. `speed_report` pairs blocks by `block` number and never reads `args` either. The record carries both fields (`cmd_run` writes `registry_sha256` and `args`).

**Problem:** Part B's rule is "APC at most 5 % slower." The APC setting (`--apc-max-hot`, `--apc-memory-limit-gb`) changes how the pool serves requests and therefore the speed. If two APC blocks were run with different settings (e.g. the operator tries `--apc-max-hot 2` for one block and `--apc-max-hot 1` for another, or forgets `--apc-memory-limit-gb` on one), the report pairs them as if they were the same arm, takes the median of their ratios, and can return PASS (or SLOWER) from a mixture that measured no single setting. The same gap lets a block run from a different arm worktree (different `registry_sha256`) into the same report.

**Failure scenario in the planned runs:** The operator runs 5 shipped blocks and 5 APC blocks from the report's commands. The commands carry `--apc-max-hot <N> --apc-memory-limit-gb <G>` as placeholders. If the operator fills them differently for two APC blocks (a plausible copy-paste mistake, since the values are chosen per the proposed setting), `report` accepts all ten records (same `inputs_sha256`, same `instrument_sha256`, same `pins`), pairs them by block, and returns a verdict from a mixture of two APC configurations. About 6 GPU hours (part B) can produce a PASS that no single setting earned.

**Proposed change:** In `report` (or `speed_report`), refuse if the APC arms' `args.apc_max_hot` / `args.apc_memory_limit_gb` / `args.apc_env` differ across records, and if `registry_sha256` differs across records of the same arm. State the APC setting in the report's output.

---

## Finding S13 — `run_switch` reruns an item without clearing the APC pool, so the rerun is always rejected

**Location:** `benchmark/bench/m87_s3_speed.py` `run_switch` (`:819`–`:824`) and `item` (`:776`–`:782`).

**Severity:** minor.

**Evidence:** confirmed. `run_switch` calls `item(lambda r=r: timed(...), r["rid"])`. `item` reruns `timed` once on `S1.InstrumentFault` (a missing route line). Unlike `run_speed`'s `one()`, `run_switch` does not call `live.cache_reset()` before the request; the pool is intentionally kept across the schedule (that is what the hot/parked/cold ways measure). On the first attempt the request was sent and its prefix was stored in the pool; the fault is raised later in `S2.log_text`. The rerun sends the same request into a pool that now holds that prefix, so `cached_tokens` is no longer 0 for a cold (turn-1) row and no longer equals `expect_reuse` for a boundary (turn-2/3) row (the pool holds the full prompt the first attempt prefilled). `problems` then adds "not cold: N tokens reused" or "reused N, not the intended boundary", and `keep` moves the row to `rejected`.

**Problem:** A transient harness fault (a route line not flushed to the worker log within `ROUTE_WAIT_S`) on any switch row causes the rerun to be rejected for a reuse reason that blames APC's pool, not the harness. The operator sees "not cold" or "wrong boundary" and can read it as APC mis-serving the request.

**Failure scenario in the planned runs:** During part C 1 (about 0.5 h each for `--apc-max-hot 1` and `2`), one of the 9 switch rows has a late route line. The rerun rejects it. The switch table for that `--apc-max-hot` value is missing the row, and the `rejected` reason reads as an APC reuse fault.

**Proposed change:** In `run_switch`, do not use `item` for reruns: a missing route line in the switch part should abort the leg (as a transport error does), since the pool state cannot be reproduced. Alternatively, record the first attempt's `cached_tokens`/route and reuse them on a harness fault, only refetching the log.

---

## Finding T6 — `compare` does not require both certifying sessions to be present

**Location:** `benchmark/bench/m87_s3_tg1.py` `compare` (`:765`–`:779`) and `paired` (`:608`–`:621`).

**Severity:** minor (major if the operator ever deviates from `s1 s2 reload`).

**Evidence:** confirmed. `cert = [s for s in ("s1", "s2") if s in bs]` takes whatever certifying sessions exist in both arms. `paired(bm, am, cert)` then pools exactly those. If `s2` is absent from both arms (e.g. the operator ran `s1 reload` instead of `s1 s2 reload`), `cert = ["s1"]`, the headline `verdict.paired` is computed from s1 alone, and the record's `verdict.sessions` field is the only trace that s2 was never measured. Nothing refuses.

**Problem:** Spec D 3 requires "two independently loaded sessions with different schedules." The tool can return a PASS (or LOSS) having measured only one. F1's proposed fix (per-session verdicts, no pooling) does not cover this: with only s1 present, "each certifying session is PASS" reduces to "s1 is PASS."

**Failure scenario in the planned runs:** The long leg is `s1 s2 reload`. If the operator omits `s2` from the CLI (a plausible mistake — the smoke is `s1` alone, and the long leg adds `s2 reload`), both arms finish with `s1` and `reload`. `compare` writes a headline verdict from s1 only. About 12 GPU hours of APC tg1 can yield a PASS that s2 never confirmed. (If s2 is run but aborts, the chain's status is not `finished` and `load_arm` refuses, so the gap is specifically the omitted-session case.)

**Proposed change:** In `compare`, refuse (or mark the headline UNDECIDED) when `set(CERTIFYING) - set(bs)` is non-empty, stating which certifying session is missing.

---

## Finding T7 — `compare` does not verify the registry differs only in the APC keys

**Location:** `benchmark/bench/m87_s3_tg1.py` `identity` (`:548`–`:566`) and `identity_problems` (`:577`–`:602`).

**Severity:** minor.

**Evidence:** confirmed. `identity` drops `pinned.registry_sha256` and strips the APC keys from the worker `fingerprint.entry`. `identity_problems` compares the rest. The served entry's non-APC keys are caught through the fingerprint, but a change to a non-served registry entry (or a comment, or a served entry's non-fingerprint field) changes `registry_sha256` and nothing else, and is not refused because `registry_sha256` was excluded. `require_served_entries` only checks the served entries' APC keys, not the full registry diff. (Contrast r1_identity's `apc_registry_change`, which does check the full diff for D 1.)

**Problem:** The spec says the arms differ in APC alone. A registry change beyond the APC keys on a non-served entry is an unmeasured difference that `compare` silently allows.

**Failure scenario in the planned runs:** The operator hand-edits the APC arm's `main_models.yaml` to add the two APC keys and accidentally also changes a non-served model's entry (or a comment). `compare` accepts the arms, and the verdict is attributed to APC alone.

**Proposed change:** In `compare`, require the two arms' `registry_sha256` to differ, and (for the APC arm) verify the registry diff is exactly the two APC keys added in place, as r1_identity's `apc_registry_change` does. If a full diff is not available at compare time, at least record both `registry_sha256` values in the verdict and name the absence of a diff check.

---

## Scope request

The Instruments bullet "the tg1 runner: an APC arm, recorded in its identity; today its checks refuse an APC environment" is satisfied by the tg1 candidate. The same bullet for `bench.r1_identity` is satisfied by the served candidate. No additional scope is requested beyond the four findings above.

---

Nothing else of substance was found in the areas the question highlights (what is timed; same-work-same-starting-state; pairing and interval; dropped rows and bias; worker-line facts; message comparison and share) that is not already in F1–F11 or F1–F5.
