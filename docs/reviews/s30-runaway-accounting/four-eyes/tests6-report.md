`test_fix_round2.py` is written: 29 tests, all passing on candidate 3. All of `s30c_frozen` on candidate 3 is **174 passed, 0 failed** (145 frozen plus 29 new). My frozen files are unchanged. I did not re-run the wider non-docker suites this round; the implementer reports they fail only as on the baseline.

## New tests (`test_fix_round2.py`)

Class (a) reproduces a failure the fix round repairs. Class (b) preserves an invariant. Class (c) is new behaviour. "On cand 2" is my reading of `candidate2.diff`, because I can't switch copies.

**Finding 1 (P10), every flat reader.** The readers are `session_rows`, `session_slots`, `load_attempt`, `_kv_load_attempt` and signals' `_plain_attempt`. All run over real on-disk attempt layouts.

| Test | Class | Cand 3 | On cand 2 |
|---|---|---|---|
| Discarded candidate + normal rerun: every reader reads the rerun's row | (a) | pass | fails: `session_slots` doesn't exist, and a second row of one id is a "duplicate row key" refusal |
| Discarded candidate + promoted rerun: every reader reads the promoted `tool_call_runaway` row | (a) | pass | fails, same cause |
| Accepted attempt's item record used, superseded attempt's ignored | (a) | pass | fails: `load_items` has no `slots=`, so `<slot>.json` and `.r1.json` clash |
| True duplicate still refused, 5 readers | (b) | pass | pass |
| Plain leg unchanged through every reader | (b) | pass | fails only on the missing `session_slots` |
| Promoted rerun not standing on its record refused | (b) | pass | pass |

**Finding 2 (P9), through the real `P426Hooks` done hook** (fake-ops world of `test_b2_frozen_s4_reconcile`).

| Test | Class | Cand 3 | On cand 2 |
|---|---|---|---|
| ON arm, proven, no completed request: accept, engagement not observable | (a) | pass | fails: it invalidated here |
| ON arm with completed requests and no drafter counters still invalidates | (b) | pass | pass |
| Engaged ON arm accepted; OFF arm proven accepted | (b) | pass | pass |

**Finding 3 (P11), hook half through `P426Hooks`; chain half through the done barrier.**

| Test | Class | Cand 3 | On cand 2 |
|---|---|---|---|
| Proven + accounting-only fault → `accounting_fault` disposition, sidecar and sealed record | (a) | pass | fails: it returned `harness_fault` (rerun) |
| Accounting fault without a proof → rerun | (b) | pass | pass |
| Chain promotes it with the accounting marking, no rerun | (a) | pass | fails: it was discarded |
| Accounting disposition without a proven record (3 variants) → discarded | (b) | pass | pass |
| `load_slots` scores a promoted candidate carrying the accounting marking | (a) | pass | fails: `load_slots` refused it |
| Unproven candidate with an accounting marking still never scored | (b) | pass | pass |

**Finding 4 (P12), full gate state after un-charging.**

| Test | Class | Cand 3 | On cand 2 |
|---|---|---|---|
| Eighth identical call: the whole gate state and report equal the pre-charge state, including crossing metadata and `post_threshold_tokens_known`; primary is the candidate | (a) | pass | fails: only 3 fields restored, crossing metadata left set |
| A hard-ceiling crossing decided before the errored part is kept, and the earlier kill keeps precedence | (b) | pass | probably passes |
| Completed steps stay charged; the errored part is not a tool event | (b) | pass | pass |

**Finding 5 (GLM), through `P426Hooks`.**

| Test | Class | Cand 3 | On cand 2 |
|---|---|---|---|
| No failure line on a settled window → `harness_fault` | (a) | pass | probably passes |
| Empty log, ON arm → `invalidate` | (a) | pass | probably passes |
| Empty log, OFF arm → `harness_fault` | (b) | pass | probably passes |
| T below M − I → `harness_fault` | (c) | pass | probably passes |

I see no change for finding 5 in `candidate3.diff` beyond finding 2's, so I can't identify a test that separates cand 2 from cand 3 for it.

## Candidate 3 review

**Correct as read.**
- Finding 1 resolves a duplicated id through `load_slots`: the scored slot's row, and every other row must be a superseded harness-fault attempt's own row from its own file. Anything else refuses.
- The un-charge restores the whole tool state and keeps changes made by later events.
- The accounting-promotion path requires a sealed record that is invalid, class `accounting`, case `tool_call_runaway` and has a passing `runaway_proof`.

**Boundary note 1 (item-record check moved from `session_rows` to its callers): no unchecked consumer.** The only production callers of `session_slots` are `load_attempt`, `_kv_load_attempt` and `_plain_attempt`, and each runs the promoted-record check. A bare `session_rows` call is test-only.

**Boundary note 2 (A1–A7 / KV `load_items` refusing sidecars): real, and it does leave a consumer unable to read a slot.**
- I wrote `.accounting.json` and `.harness_dnf.json` sidecars into a promoted-rerun leg and a plain leg. `load_attempt` and `_kv_load_attempt` refuse both with "item record … is mis-slotted". `_plain_attempt` and `session_rows` read them because they load no item records.
- The plain-leg refusal is pre-existing for any accounting fault or harness DNF.
- What is new is the exposure. Finding 3 now writes an accounting sidecar for a promoted runaway. The discard route's terminal state, a second fault, ends as `harness_fault_dnf` with a `.harness_dnf.json`. B8 A1–A7 and the KV loader therefore cannot read a tg1-p426 leg holding either.
- B8-A8 (the tg2 path) reads both.
- I found no unread-slot case on the A8 path or for ordinary promoted and rerun slots.

I did not add a test asserting this limitation. Say if you want a characterization test.

## Verdict

**Merge.** Finding 5 has no test that separates cand 2 from cand 3, as noted above. Before the next tg1-p426 leg is read by A1–A7 or KV, decide on boundary note 2: either make `load_items` skip those two sidecar kinds, as the A8 loader does, or record that legs containing them are readable only by the A8 path and the signals' plain reader.
