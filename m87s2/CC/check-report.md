# Check report: M87 stage 2, slice C (scopes 7 and 9)

Candidate: `../C/joined-1.diff` applied on `89d721f4`, staged in this copy. `import mlx_vlm` resolves to the copy (`check/mlx_vlm/__init__.py`). I credit the implementer's runs (1115 passed, 1 xfailed; 3165 passed, 24 skipped; 9 in `test_native_retention_capacity.py`) and did not repeat them. I did not run the dev audits.

## 1. The list as first written

It is in `../CC/list.md`, written from `s44` and `s40` before I opened the candidate, its report or its tests. In short:
- **Behaviours (15):**
  - charge before the first model work, on every route
  - charge = the most it can add
  - room made in scope 4's order
  - a waiter never blocks the GPU thread
  - refusal only when it cannot fit, with the capacity error on each endpoint
  - paused state is resident and never dropped
  - every charge ends exactly once, and the cache limit is restored
  - serial chat against batch waiter, both orders
  - window fold
  - reset and unload with charges held
  - the legacy inline chat
  - what the memory line says of a waiter
  - no APC manager on the batch engine
  - scope 9 removal
  - APC off changes nothing
- **Boundaries:** a row wider than the capacity, `max_tokens` absent or 0, `engine_bytes` between admission and the first allocation, a join, a filter, two groups, an exactly-fitting request.
- **Threats:** T3 (a chat dropped for a waiter), T4 (the limit crossed), a request that waits for ever, a leaked charge, a charge given back early, the GPU thread blocked.
- **A randomised schedule** with fixed seeds, and the designer's question.

## 2. The designer's question: what does a lone short `/v1/completions` add at its peak, and what is it charged?

**Measured** (`../CC/tests/test_m87s2_probe_c.py`, tiny Qwen text, the real engine and allocator, `KV_PREALLOC_TOKENS` = capacity, one 3-word prompt, 8 tokens, CPU). Peak is the true peak minus active before the first admission.

| capacity | F (`pool.floor_bytes`) | charge | measured peak above start | charge / F | peak / F |
|---|---|---|---|---|---|
| 512 | 66,848 | 288,904 | 218,108 to 239,108 | 4.3 | 3.3 to 3.6 |
| 4096 | 525,600 | 1,206,408 | 529,550 | 2.29 | **1.007** |

- At capacity 4096 the peak is F plus about 4 KB, and the charge is 2F plus about 155 KB. The charge is 2.3 times the peak.
- At capacity 512, workspace dominates (a fixed tiny-model cost of about 150 KB). The peak is still F plus workspace, and the charge 2F plus workspace is 2F plus 155 KB against a peak of about F plus 150 to 170 KB. The charge is never below the peak.
- With F = 5 GB the charge is about 10 GB for a request that peaks near 5 GB.

**Which engine steps really hold a second copy** (read in `generate/ar.py` and `models/cache.py`):
- `GenerationBatch.extend` (`ar.py:2241`) calls `_extend_cache(self.prompt_cache, other.prompt_cache)`. When the generation batch is empty it returns `cache_b` itself (`ar.py:1496-1500`). Nothing is copied.
- A non-empty join goes through `BatchKVCache.extend` (`cache.py:1855`). It pads, then `mx.concatenate`s. The inputs, any padded copies and the merged cache are alive together, so it is a second copy of the group's rows plus the newcomer.
- `filter` (`cache.py:1834`) copies `keys[batch_indices]` while the old tensor is alive. It is a second copy of the surviving rows, and only when at least one row stays. `filter([])` clears.
- **A lone row is not joined and not filtered.** Its peak is one floor plus workspace. **The second copy exists only when the group already has rows**, at the join or at a row's exit with survivors.

**Is the term bounded correctly in the multi-row case?** Yes, in total. With N rows each charged 2F, the group holds NF, and the outstanding amount is (N+2)F when a new row joins. The join transient is the old NF plus the new F plus the merged (N+1)F, which is 2(N+1)F. That equals the held plus the outstanding, so `ROW_TRANSIENT=2` is tight across the group. It is slack only because each row also pays for its own transient up front.

**What to change** (the fix round decides): charge a row F plus workspace when its group has no active row. Charge the joiner the transient at the join: `held_group + own row`. A leaving row's filter copy is covered by the survivors' outstanding. A lone row then costs about F instead of 2F, and a later joiner pays for the doubling it causes. This also applies to a resume: see finding 1.

## 3. Tests added (`../CC/tests/test_m87s2_check_c.py`, 56 tests)

Run: `../impl/.venv/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 -n 4 ../CC/tests/test_m87s2_check_c.py` gives **54 passed, 2 failed** in about 9 s. The 2 failures are the two defect reproductions. The probe file `test_m87s2_probe_c.py` (3 tests, the designer's measurement) passes and prints numbers only.

| test | class | outcome |
|---|---|---|
| `test_a_random_schedule_keeps_the_ledger_honest[0..39]` (40 seeds) | invariant | pass |
| `test_the_random_schedules_reach_every_decision` (control: the seeds include admits and waits) | invariant | pass |
| `test_a_resume_is_not_charged_for_the_state_it_already_holds` | **reproduces a defect** | **FAIL** (finding 1) |
| `test_a_lone_row_is_charged_twice_what_it_peaks_at` | **reproduces a defect** | **FAIL** (finding 2) |
| `test_a_wider_row_is_charged_in_proportion` | invariant | pass |
| `test_a_charge_for_a_narrower_peer_widens_the_group_not_the_peer_twice` | invariant | pass |
| `test_refusal_and_wait_leave_no_charge_no_window_and_no_lowered_limit` | invariant | pass |
| `test_a_failed_release_does_not_leave_the_cache_limit_down` (hold, exception, release; a second release is harmless) | invariant | pass |
| `test_settle_gives_back_each_charge_once_and_only_when_the_row_left` | invariant | pass |
| `test_a_waiter_behind_a_continuation_that_never_resumes_is_served` | new behaviour (not asserted by the candidate) | pass |
| `test_an_inline_chat_is_charged_while_it_runs_and_waits_for_a_row` | new behaviour | pass |
| `test_a_chat_waiting_behind_a_batch_waiter_is_not_dropped_for_nothing` (T3: the idle chat is untouched while two waiters wait) | invariant | pass |
| `test_every_way_a_waiting_request_ends_closes_its_windows[refused, cancelled, failed, done]` | invariant | pass |
| `test_the_tq4_gate_namespace_is_gone_and_the_disk_namespace_is_upstreams` (scope 9) | new behaviour | pass |

**What the random schedule covers.** Each seed runs on a real `ResponseGenerator._run` thread over the candidate's fake engine, with 5 to 14 requests, a tight limit of 1.25 to 4.5 charges, 70% of the idle chats dropped first, and random sleeps between arrivals. The mix is batch rows, serial chats, cancels after 0, 1 or 2 tokens (a cancel after 0 hits a waiter), failures at start and in the engine.

Asserted:
- nothing hangs (25 s cap per client)
- every request gets exactly one terminal item and nothing after it
- start order equals arrival order
- at every engine step the charged uids equal the active rows (a start that failed in the same pass is unbound until that pass's settle: transient and conservative, so excluded)
- a decision other than `admit` leaves pool state and pool log unchanged
- no `admit` leaves `resident + pending + reserve` above the limit
- no engine sample above the limit
- at the end: no charge, `pending() == 0`, `_saved_cache_limit is None`, the process cache limit restored, no open window, no engine with active rows

All 40 seeds pass, so I found no defect through it.

**Limits of that evidence.** The engine is a fake that allocates one row at insert and never models the join or filter transient. The serial route is also fake. The invariants are the ledger's, not the allocator's.

## 4. Findings

**1. A resume is charged for state it already holds.**
- **Severity:** minor.
- **Where:** `_schedule_continuations`, `generation.py` around 4249: `charge_for(prompt_tokens=held.charge.width, max_tokens=0, key=key)`, then `decide`. A refusal ends in `raise ValueError(...)` and `session.dispose`.
- **Scenario:** a paused row's checkpoint of one row is resident (counted in `pool.resident()`). Resuming it moves that state into the engine. The resume is charged `ROW_TRANSIENT`×row plus workspace on top, so it is counted about twice. With the limit at resident + 0.5 row, which holds a lone resume (it adds about nothing), the decision is `refuse`. The session is disposed with "Insufficient memory for serial prefill. Retry the request." Test: `test_a_resume_is_not_charged_for_the_state_it_already_holds`.
- **Why only minor:** a resume first makes room, so with idle chats it only drops up to one extra floor of them for nothing (T3-shaped, not a loss with a wrong reason). It becomes a refusal only when the pool is full with paused and running state.
- **Fix:** charge a resume only the transient (the join copy of the group's rows), not a whole row.

**2. A lone row is charged `ROW_TRANSIENT` rows.**
- **Severity:** minor. It is the designer's own point, and it is a waste, not a safety problem.
- **Evidence:** section 2. Test: `test_a_lone_row_is_charged_twice_what_it_peaks_at`.
- **Consequence:** under the 45 GB limit with F about 5 GB, a lone `/v1/completions` costs a chat its place for about 5 GB it never uses.

**3. The tower charge before routing can drop the request's own record.**
- **Severity:** minor, and I did not reproduce it on a served path.
- **Where:** `dispatch.py:1529`, `_charge_towers(...)` inside `if not defer_pictures:`.
- **Scenario:** at that point `serial_pool.lease` is still `None`. `make_room` has no restore source to protect and no own-record to rank last (`_in_use` and `_own_old` both read the lease). It may drop the chat's own record for the towers. The only model that reaches this path today is `granite_docling` (the only `resolve_generation_inputs`). The second call site (`dispatch.py:2006`) is after routing and is protected by the lease.
- **Not tested:** I could not drive it without a real granite model.

**4. The serial gate bound is smaller than a real need** (the implementer disclosed this).
- **Severity:** minor.
- **Scenario:** `_serial_turn` waits only on `floor + load_workspace + towers` (`generation.py` around 3897). A restore or copy decided later, by stage 1's own checks with `pending()`, can need more (`size + max(size, rest)`, or `compact + stage + need`). Such a request can be refused with 503 although a running row's end would make room. That is against "refusal only when it cannot fit", but it is bounded to the serial route and reported.
- **Not tested:** the host's serial route is fake, so a test here would only assert the fake. I could not reproduce it with the real route without weights.

**5. Smaller observations, no action needed:**
- `WorkerAdmission.settle` releases a charge whose uid is `None` at once. That is only reached in the same pass after a failed start, never between `decide` and `bind`, so it is not a defect.
- Resumes are skipped while any waiter waits (`_admission_waiting`). That is safe (rows end), but a paused continuation can be starved behind a long chain of waiters.
- Fork markers: the implementer reported `check_fork_markers` red on slice B's `_cache_picture_features`. I did not re-run it.

**Same kind as the known tower charge:** `media_bytes` charges 4 bytes per activation and the `heads * n²` score term for every tower. Its constants (`kept = (layers+8)*n*width`, `merged = 2*n*out`) are also upper bounds that ignore fused kernels. The designer already knows the score term; the others over-charge in the same direction and will be repaired together.

## 5. Defects I could not reproduce

- **A leaked or early-released charge:** none, in 40 random seeds with cancels at each stage, start failures, engine failures and unload. Cancel, failure and finish each give the charge back once. The ledger stayed equal to the active rows at every engine step.
- **A waiter that waits for ever:** none. Behind a never-resumed continuation, a waiter that fits beside the paused state is served, and one that does not is refused at once, since the paused state is the only holder.
- **A chat dropped for a waiting or refused request:** none. The pool state and log were unchanged after every non-admit decision in every seed, and in the targeted test.
- **The cache limit left down after an exception:** none. `release` is idempotent, and the teardown releases.
- **The GPU thread blocked while it alone could free the memory:** none. Rows step in the same pass as the waiting head.
- **Window leaks:** none for refused, cancelled, failed or done.

## 6. Faults in the implementer's tests

- `test_the_success_trace` and similar rely on an `_Host` that never models the engine's join or filter transient, and the serial route is a fake. The ledger invariants hold there, but nothing there checks `ROW_TRANSIENT` against an allocator. The one real-allocator check (`test_rows_run_within_their_charges...`) passes because the charge is about twice the peak (see section 2), so it would not notice a charge that is too small by up to half.
- The `settle`-never-releases mutation hangs the file instead of failing (as the implementer's report notes). A test with its own time limit would be better.

## 7. Deviations from the specification

- No deviation found in the mapping: `/v1/completions`, `/v1/responses` and chat answer 503 with `serial_apc_capacity_unavailable` or its stream form, and `/v1/messages` answers 503 `overloaded_error`. The implementer's own test covers it. Stage 1's capacity error is the same class everywhere.
- Scope 7 says a request that "cannot fit although everything idle was dropped" is refused. A resume that adds nothing real is refused on a double-counted charge (finding 1): a deviation in effect, minor.
- Embeddings, reranking, audio and image generation are outside the worker and not covered, as disclosed. Diffusion and distributed workers are likewise outside it.

## 8. Verdict

**Merge.** Fixes recommended, none a blocker:
1. Charge a lone row about one floor (no join, no filter). Charge a join the doubling it causes (the group's held rows plus its own).
2. Charge a resume only what it adds beyond the checkpoint it already holds (the same rule).
3. In `dispatch.py:1529`, protect the request's own record, or move the charge after routing.
4. The designer's tower-charge repair (fused attention, about 0.9 GB constant), with the same upper-bound review of the other terms.

I did not check the real-weights behaviour, the dev audits, or the other endpoints' error mapping beyond reading the diff and the candidate's own test of it.
