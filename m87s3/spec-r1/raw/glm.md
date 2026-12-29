I've read the spec, its dependencies (`stage2.md`, `stage2-instrument.md`, `stage2-results.md`, `umbrella.md`, `rulings.md`, `joint-decoding.md`, `join_prototype.py`), and the code it touches (`turboquant.py::BatchTurboQuantKVCache`, `apc_admission.py`, `apc_serial.py`, `generate/ar.py`, `generate/dispatch.py`, `tq4_fast.py`, `server/generation.py`). Findings below.

---

## F1 — Major (confirmed)

**Location:** `SPEC-stage3.md` Part A.3 and Acceptance A2 (lines 27, 35–37).

**Problem:** The spec names only `PINNED_COPIES` as the admission constant that changes with the repair ("Its constant for this layout (`PINNED_COPIES`) goes or changes with it"). But the admission prices the join/leave with several other quantities that all depend on the engine's `extend`/`filter` behaviour, which the repair changes:

- `_join_peak` (`apc_admission.py:549`) — models the join peak as `held + incoming + n*row + merged`, all resident at once. The repair evaluates and frees layer by layer, so this sum no longer represents the real peak.
- `ROW_TRANSIENT` / `ROW_COPIES` (`apc_admission.py:24, 27`) — price the unpinned merged cache's growth + decode-step copy. The layer-by-layer repair reduces this transient too.
- `lingering` / `_LINGER_STEPS` (`apc_admission.py:48, 369, 659–680`) — keeps a leaver's KV charged for 2 steps because today's `filter` is lazy. The repair frees during `filter`, so `lingering` overcharges (the leaver's KV is gone from `engine_bytes` but still in `lingering`, inflating `outstanding()`).

A build that updates only `PINNED_COPIES` and leaves the rest unchanged either **overcharges** (the `lingering`/`_join_peak` terms stay at the old engine's level → A3's third request still waits, failing A3) or **undercharges** on orderings not in A2's single schedule (the charge is below the real peak → T2, the limit is crossed).

**Failure scenario:** The builder changes `PINNED_COPIES` from 3 to 1 and ships. `_join_peak` still returns the old-engine peak. `lingering` still counts a leaver for 2 steps. On A2's fixed schedule the charge happens to cover the peak (the schedule's widths are benign). On a different ordering — a short row joining a near-full group, then leaving first — the real peak exceeds the stale `_join_peak` in some window; the charge is below the peak; under a 45 GB limit a third request is admitted that shouldn't be; the worker crosses the limit. T2 realised.

**Proposed change:** Replace A.3's "Its constant (`PINNED_COPIES`)" with "the admission's join/leave pricing — `PINNED_COPIES`, `_join_peak`, `ROW_TRANSIENT`/`ROW_COPIES`, and the `lingering`/`_LINGER_STEPS` mechanism — is re-derived against the repaired engine's measured peak." Then extend A1 (not just A2) to compute the admission's charge for every hermetic ordering and assert it covers the measured peak in every window — A1 already runs every ordering on real arrays, so the charge check is free there. A2's single-schedule check stays as the on-weights confirmation.

---

## F2 — Major (confirmed)

**Location:** `SPEC-stage3.md` Acceptance A2 (line 35): "the charge covers the peak in every window."

**Problem:** The charge-covers-peak check runs on **one fixed schedule** ("one schedule fixed by step counts (three rows, two joins, three leaves, 2K to 32K tokens)"). A1 checks the *engine's* peak is bounded in every ordering, but does **not** check the *admission's charge* covers that peak. A2 checks the charge covers the peak, but on one schedule only. So a wrong build with a charge below the real peak on a different join/leave ordering passes A1, A2, and A3.

This is the T2 threat ("the charge is below the real peak and the limit is crossed") realised through a gap between A1 (every ordering, engine peak only) and A2 (one schedule, charge covers peak).

**Failure scenario:** Same as F1's, but the cause is a schedule gap rather than an unnamed constant. The builder re-derives `PINNED_COPIES` correctly but leaves `_join_peak`'s `incoming` term undercounting the case where the incoming row is wider than the peers (a "longer joins shorter" ordering). A1's hermetic test checks the engine peak for that ordering but not the charge. A2's schedule happens to join shorter-to-longer. The undercount is not caught; the limit is crossed in production when a long request joins a short batch.

**Proposed change:** Move the charge-covers-peak assertion into A1, computed for every hermetic ordering against that ordering's measured peak. A2 keeps the on-weights confirmation. This closes T2 across orderings, not just one schedule.

---

## F3 — Major (hypothesis, grounded in `stage2-instrument.md` and `apc_serial.py:50`)

**Location:** `SPEC-stage3.md` Part C2 (line 52) and Instruments (line 81).

**Problem:** Part B specifies "at least 10 minutes idle between arms" to avoid T4 ("a speed loss hidden by the state of the box"). Part C2 (switch cost at 32K/128K/255K) specifies no inter-cell idle. The Instruments section says the driver "refuses a busy idle GPU and records the macOS version" but does not idle the allocator cache between C2 cells. APC holds MLX's allocator cache at 1 GiB (`SERIAL_WORKING_SET_RESERVE_BYTES`, `apc_serial.py:50`); the shipped cache does not. After one C2 cell the allocator cache is in a state the next cell inherits. Switch cost (compact + expand) is exactly the operation whose transient the allocator cache state affects. So C2 risks measuring the box's allocator state, not APC's switch cost — the T4 failure mode, in a part whose results feed the defaults (C4).

**Failure scenario:** C2 runs 32K → 128K → 255K back-to-back. The 32K cell leaves the allocator cache warm. The 128K cell's compact+expand benefits from the warm allocator and reports a switch cost 30% lower than a cold start. The designer proposes `apc_max_hot=2` based on the cheap switch. On a 64 GB machine where the allocator is cold (real pressure, which C506 says is untested), the switch is 30% more expensive, and `apc_max_hot=2` thrashes.

**Proposed change:** Apply Part B's inter-arm discipline to C2's inter-cell discipline: at least 10 minutes idle (or an explicit `mx.clear_cache()` + idle) between C2 cells, and record the allocator-cache state at each cell's start. State in C2 that the switch-cost numbers are conditional on a cold allocator, since that is the 64 GB reality.

---

## F4 — Minor (confirmed)

**Location:** `SPEC-stage3.md` "Order and cost" (line 89) and Open question Q1 (line 99).

**Problem:** The stage budget is stated as "About 35 GPU hours." D3 is "about 12 h" and tg2 is "about 21 GPU hours." The 35 h figure sums to 35 only if tg2 does not run (23 + 12 = 35). If tg1 is undecided and tg2 runs, the total is ~56 h. The spec does not state this contingency. Two people planning the stage would plan differently for 35 vs 56.

**Proposed change:** State the budget as "About 35 GPU hours without tg2; about 56 if tg1 is undecided and tg2 runs." The operator ruled C506 on scope; the contingency is the designer's to disclose.

---

## F5 — Minor (confirmed)

**Location:** `SPEC-stage3.md` Acceptance A4 (line 39) and Part A.5 (line 29).

**Problem:** A4 says "The shipped route answers as before on all six served models, APC off (`bench.r1_identity`)." The repair changes `BatchTurboQuantKVCache.extend` and `filter` (`turboquant.py:7141`), which are only exercised when rows join or leave a batch. `bench.r1_identity` sends single requests (stage 2 results: "143 requests per arm... judging, code, long context, math, tools, and pictures"), which don't trigger `extend`/`filter`. So A4 verifies the repair doesn't break the single-row path, but "the shipped route answers as before" reads as covering the batch path too, which A4 doesn't. A1/A2/A3 cover joined rows; A4 doesn't.

**Failure scenario:** A reader concludes from A4 that joined-row outputs are unchanged on the shipped route. They are not — A4 doesn't send joined rows. A subtle `extend` bug that changes joined-row outputs on `/v1/completions` (APC off) passes A4 and is caught only by A2's single schedule.

**Proposed change:** Reword A4 to "The shipped route's single-request outputs are unchanged on all six served models, APC off (`bench.r1_identity`); joined-row outputs are covered by A1 and A2." Or add a joined-row case to `bench.r1_identity` on `/v1/completions`.

---

## F6 — Minor (hypothesis, grounded in `stage2-instrument.md` Part S VOID rules)

**Location:** `SPEC-stage3.md` Part D2 (line 64) and D2's failure handling (line 66).

**Problem:** D2 requires "Parts P and S on all five served chat models." Stage 2's instrument was built and validated on two models; the spec extends it to three more ("bench.m87_s2_served: three more models"). Part S's witness uses the A1 harness (`test_m87s2_a1.py`) per layout. If a new model's layout (e.g., a nested recurrent variant) is not handled by the A1 harness, Part S is VOID for that model, not FAIL. The spec says "A model that fails is not switched in stage 4; the others are." A VOID is not a failure per stage 2's instrument ("a way that does not occur... is VOID, named"). So a model with a VOID in Part S is in a gap: not passed, not failed, not explicitly "not switched."

**Failure scenario:** One of the three new models has a nested layout the A1 harness doesn't cover. Part S is VOID. The operator reads "a model that fails is not switched" and switches the model (VOID ≠ FAIL). The model's warm restores are uncertified on APC.

**Proposed change:** Add to D2: "A model that does not PASS both Part P and Part S — FAIL or VOID — is not switched in stage 4."

---

## F7 — Minor (hypothesis)

**Location:** `SPEC-stage3.md` Part B rule (line 43).

**Problem:** "APC is at most 5% slower in every cell (median)" with "at least three times per arm." A median of 3 samples is noisy at a 5% threshold. C172/C173 (the cited statistical rules) govern A/B verdicts (better/worse/wash with MDE), not a 5% median threshold. Two people running 3 samples per arm may get medians on either side of 5% for the same true slowdown, producing different verdicts. A false negative (true slowdown >5%, median ≤5%) hides a T4 loss; a false positive triggers a reserve-raising investigation.

**Proposed change:** Either raise the minimum sample count for Part B (e.g., 5–8 per arm, justified by the MDE at the 5% threshold), or restate the rule in C172's vocabulary (WASH with MDE ≤ 5% ships, else investigate). The current "median of ≥3" is not tied to either framework.

---

## Scope request SR1

**Location:** `SPEC-stage3.md` Part A.3 (line 27).

Beyond the request, it would strengthen the stage to require, as part of A1, that the admission's **full** join/leave pricing (all of `PINNED_COPIES`, `_join_peak`, `ROW_TRANSIENT`/`ROW_COPIES`, `lingering`/`_LINGER_STEPS`) is re-derived against the repaired engine and that every hermetic ordering's charge covers that ordering's measured peak. This is the union of F1 and F2's proposed changes, stated as a requirement rather than a fix to existing text. It is the single change that closes T2 across orderings instead of on one schedule.

---

## What I did not find

- No defect in the D4 verify-written-rows claim: L14 already names the case unreachable on the thinking path, and the spec's escape hatch ("If APC keeps verify-written rows where the shipped cache does not, those requests are measured on their own before certification") covers a wrong code reading.
- No defect in the carry-over from D1 identity to single-request certifications: D1 verifies the code path is the same (empty pool = cold = same prefill partition), which is sufficient for single-request certifications regardless of sampling.
- No defect in the fp16 exclusion (Q2): C506 names the TurboQuant cost, and the fp16 over-charge is a known residual (L79), not a supported path that fails.
- No defect in A2's peak bound ("twice one layer's rows of that group" = 2N/L full-length rows): the prototype's 0.15–0.25 caches (for 16 layers, N=3) is below 2·3/16 = 0.375, so the bound is achievable.
