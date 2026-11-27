I have enough to write the review. Let me compose the findings.

## Dispositions of prior findings

**Round 1 (spec v1.1, adopted, not re-reviewed)** — all RESOLVED in candidate 2:

- **R1 (probe emits candidate, chain promotes from server record):** RESOLVED. `token_turn_gate.reconcile(..., runaway_candidate=self.p426)` only on p426 arms; the probe emits `RUNAWAY_CANDIDATE`, never `TOOL_CALL_RUNAWAY`. Promotion happens in `chain_core.pump_barrier` via `p426_runaway_facts`, which reads the sealed item record (`verdict=="reconciled"`, `case==RUNAWAY_CASE`, facts pass `runaway_fact_problems`).
- **R2 (recorded lower bound `T ≥ M − I`, named `tool_call_runaway`):** RESOLVED. `runaway_proof` requires `last >= budget - interval`; persists `tokens_at_last_telemetry`, `max_tokens`, `telemetry_interval`. Residual acknowledged in spec §"Residual".
- **R3 (registered shape, export reconciliation, errored part uncharged, allow-lists/precedence, `classify_error` unchanged, hex↔uid correlation, p426 chains only, systemic faults unchanged, no-false-credit, §4.3-unreachable):** RESOLVED. `runaway_candidate_evidence` gates the shape; `_uncharge_tool` restores gate state; `RUNAWAY_CANDIDATE` placed in `PRECEDENCE` before `budget_hit`; kills keep precedence; `classify_error` untouched; `runaway_fact_problems` ties `request_uid == int(request_id, 16)`; non-p426 chain raises `ChainAbort`; `dnf_problems`/`p426_dnf_eligible` never called for a candidate.

**Change round (designer's dispositions of candidate 1):**

- **F1 (tg1-p426/B8 readout refused promoted rows):** RESOLVED. `session_rows(reader, sdir, session, where, chain=None)` now collects candidate rows and hands them to `_promoted_candidates`, which runs `cr.load_slots(chain, attempt, check_unregistered=False)`, finds the one scored slot matching the same id/file, requires `s.row == cr.promoted_row(row, facts)`, and re-checks the sealed item record through the shared `_runaway_promotion_check` (same as A8). All three callers (`load_attempt`, `_kv_load_attempt`, `_plain_attempt`) pass `chain=chain`. Confirmed in `candidate2.diff:751-869`.
- **F5 (re-check ties `request_uid` to `int(request_id, 16)`):** RESOLVED. `runaway_fact_problems` requires `_is_int(uid) and uid == int(req, 16)`; `_RUNAWAY_RECORD_KEYS` includes `request_uid` so the sealed item record must also agree. `candidate2.diff:390-409, 811-829`.
- **DECLINED-1 (absent/never-settling worker log → integrity/systemic, never a credit):** RESOLVED by the v1.2 note. At hook level an unsettled worker stays systemic; at the proof level `data=None` → `runaway_proof` returns `(None, "no server record … withheld")` → unproven → rerun.
- **DECLINED-2 (kill-kind row carrying a candidate):** RESOLVED. `runaway_candidate_evidence` requires `outcome is not None` is false; a kill outcome keeps precedence and the shape check returns `None`.
- **ACCEPTED residual (candidate `serial`/`worker_deltas`/`started_terminated` failures rerun the item):** RESOLVED. `fault_class` returns `"unproven"` when failed checks ⊆ `ACCOUNTING_CHECKS ∪ RUNAWAY_CHECKS ∪ RUNAWAY_WINDOW_CHECKS`; the hook returns `Disposition.harness_fault` for `fault_class in ("unproven","accounting")`; the chain's candidate branch converts a non-accept disposition into `p426_barrier_harness_fault`.
- **Real-engine positive (R4) + full probe item path verified by designer's run after merge:** NOT RESOLVED by candidate 2. Criterion 5 is built (rehearsal R4, `--inject-runaway-item`/`--inject-runaway-max-tokens`) but explicitly unrun; the implementer flags two unverified assumptions (opencode 2.0.20 honouring the overlay `body.max_tokens`; the 0.8× thinking cap leaving room). This is deferred, not closed.

## Where candidate 2 credits without proof, voids on a model/item fault, changes an outcome, or leaves a consumer unable to read

- **No-false-credit:** I traced every promotion path. `load_slots` re-validates `runaway_fact_problems(last.runaway)` (T≥M−I, uid==int(hex,16), positive ints) before `promoted_row`; an unpromoted candidate or a probe row naming the promoted kind itself raises `ChainRowsError`. `_promoted_candidates` re-reads the sealed item record and requires `item_record_sha256 == rec["sha256"]`. I found no path that credits without the server record's proof.
- **Leg voiding:** `disp.kind=="invalidate"` is checked before the candidate branch and voids the leg (systemic). The candidate branch only converts `accept`→promote or non-accept→`p426_barrier_harness_fault` (item rerun). No model/item fault voids the leg.
- **Existing outcomes:** `runaway_candidate=False` is the default; the registered-shape check returns `None` for any deviation; kills keep precedence; `classify_error` is untouched. I found no changed existing outcome.
- **Consumer unable to read:** see F-new-1 below.

## Findings

**F-new-1 — major — a session that discarded a candidate and reran the item is unreadable by the flat B8/signals reader.**
- Location: `benchmark/bench/p426_verify.py` `session_rows` (duplicate-row guard, `candidate2.diff:770-780`); the discard path `chain_core.p426_barrier_harness_fault` at `RUNAWAY_STAGE` (`candidate2.diff:255-263`, `308-319`).
- Evidence: confirmed in source. `session_rows` raises `RefusalError("duplicate row key")` when the same `id` appears in two `.jsonl` files. The discard path stops the probe after the candidate row is written (`b.item0.done` carries the row) and reruns the item; the rerun's probe writes a second row with the same `id`. `fix.md` acknowledges this ("the flat reader still refuses duplicate row ids … F1 only covers sessions whose chain accepted and promoted the candidate").
- Problem: the spec's own unproven-candidate path produces a session the spec-named consumers (B8 A1–A7, signals) cannot read. The chain's `load_slots` reads per-slot/per-attempt and is fine, but the flat reader flattens by `id` across files. This is a new scenario: on the baseline the registered shape aborted the leg (no rerun, no duplicate); candidate 2 is the first done-stage rerun where a row was already committed.
- Failure scenario: a tg2 leg whose first item runaways with a worker log showing `T < M − I`. The done hook returns `harness_fault`; the candidate row is on disk; the item reruns and produces a normal row. B8 `session_rows` and `_plain_attempt` raise `RefusalError` on the duplicate `id`; the whole session (including the rerun's legitimate row) is refused.
- Proposed change: either drop the discarded candidate's row file (or its row) before the rerun so the flat reader sees one row per id, or teach `session_rows` to keep only the last row per id when the earlier one is a discarded candidate (the slot inventory already knows which attempt is authoritative). At minimum, add a test that a discarded-then-rerun session is readable.

**F-new-2 — minor — the hook-level leg-invalidation of "no failure line" / "empty window" is untested and the criterion-2 wording is in tension with it.**
- Location: `benchmark/bench/p426_hooks.py` settle/engagement checks (impl-report.md "Criterion 2 at hook level"); `frozen_tests/test_chain_promotion.py::test_no_proof_is_never_credited_to_the_model` only exercises `runaway_proof` directly.
- Evidence: confirmed the tests call `S.proof(data, interval)` / `pr.runaway_proof([], None, interval)`, not the hook. The implementer states the hook invalidates the leg (unsettled worker / engagement) for these. The v1.2 note accepts that as systemic. But criterion 2 lists "no failure line" and "withheld" as rerun cases.
- Problem: no test confirms the hook actually invalidates (vs. reruns) for an empty/absent window at done, so a future change could silently flip the behaviour and the frozen suite would not catch it.
- Failure scenario: a regression that routes an empty-window candidate to `harness_fault` (rerun) instead of `invalidate` passes the frozen tests.
- Proposed change: add one hook-level test per case (no failure line with a settled window → rerun; empty window → invalidate) pinning the v1.2 ruling.

## What the tests miss

1. **Discard+rereun through the flat reader** (F-new-1): no test reads a session that had a discarded candidate via `session_rows`/`_plain_attempt`.
2. **Hook-level no-failure-line and empty-window dispositions** (F-new-2): tested only at the `runaway_proof` level, not through `P426Hooks.after_attempt`.
3. **Criterion 5 (R4 real-engine positive):** unrun; two assumptions unverified (overlay override, thinking cap).
4. **Full probe item path** (`arm_runner._run_item`/`_main` writing the candidate row after the final grade): the implementer and the test writer both flag this as unexercised; the frozen tests cover `reconcile` and the adapter, not the row commit.
5. **`_promoted_candidates` with `chain` present but the scored slot's file path not resolving to the candidate's file** (e.g., a re-harvested attempt where the row file moved): the single-hit `hits[0]` check refuses, which is safe, but no test pins the refusal for that specific shape.
6. **A candidate whose rerun also produces a candidate that promotes** (two candidate rows for one id): the flat reader refuses on the duplicate before reaching `_promoted_candidates`; no test pins this.

## What candidate 2 does beyond the specification

1. **`request_uid` added to `_RUNAWAY_RECORD_KEYS`** (the A8 sealed-record check). `fix.md` states this "goes slightly past the brief" to keep F5 consistent. The spec's "Records" interface lists `T, M, I, the request id`; the uid correlation is a round-1 addition, and requiring the sealed record to carry it is defence in depth, not specified. Scope request, not a defect.
2. **Widened `unproven` fault class** (`p426_reconcile.fault_class`): on a candidate, `serial`/`worker_deltas`/`started_terminated` failures count as unproven (rerun) rather than integrity (leg void). This is the designer's accepted residual, not in the original spec text. Accepted, so not a defect.
3. **`nonconv_kinds` only emitted by B8-A8 when a runaway exists**, and the runaway-tax key only present when an item has it — to keep existing records byte-identical. The spec says "B8-A8 per-item kinds and the runaway tax read the kind"; the conditional emission is an implementation choice to satisfy criterion 7. Acceptable.
4. **Rehearsal R4 and the `--inject-runaway-*` probe/chain flags** — the spec's "tg2 known positive (`bench.p475_kv` positives)" was replaced by a built rehearsal because "nothing there fits" (impl-report.md). This is a scope substitution; the spec names `bench.p475_kv`, the change builds R4 instead. Scope request: confirm R4 is an acceptable stand-in for the `bench.p475_kv` positive the spec named.

## Other breakage / failures

- The implementer's and test writer's suite runs show no failures attributable to candidate 2 beyond the known missing-data (`results/m76/wave2.tg2`) and PII-refusal cases that match the recorded baseline. The two `INJECT_LANGS`-pin failures found in candidate 1 are fixed (R4 falls back to R3's language; `INJECT_LANGS` keeps `{r2, r3}`). The one unexplained transient (3 failures in one batch-1 run, not reproduced) and the `test_runserver_term` timeout are environmental/unconfirmed, not traced to the diff.
- `seed_overlay`/`seed_overlay_sha` now take `max_tokens`; `validate_leg` expects the injected item's overlay hash. A non-R4 leg passes `inject_overlay={}`, so `seed_overlay_sha(model, seed, None)` reproduces the old hash — existing legs stay byte-identical. Confirmed in `candidate2.diff:333-356`.

NOTHING OF SUBSTANCE beyond F-new-1, F-new-2, and the two scope requests above.
