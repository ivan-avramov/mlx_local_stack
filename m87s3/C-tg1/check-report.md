# Check report: tg1 APC arm (`--cache apc|shipped`, `bench.m87_s3_tg1`)

## 1. The list as first written (before opening the candidate)

1. Arm identity: the APC arm is recorded in the identity (env + registry keys). The shipped arm has APC absent. An arm whose worker shows no APC served must be refused or VOID; a shipped arm that ran with APC must be refused.
2. The arms differ in APC alone: same tasks, paired seeds, pilot slots, order, idle times and wall budget. Probe: one item per invocation (APC) against many per invocation (shipped).
3. Pool reset between items: while the previous item's last request is still being retired; an item that leaves a request running.
4. Resume or rerun after an abort on the APC arm: arm and counters kept, no pooling across arms or settings.
5. What the A4 gate and `session_cache_probe` read from an APC worker (log lines, `/metrics`, `/health`, `usage`) against the fork code.
6. `compare`: per session, clustered by item; an item missing, a DNF or a rerun in one arm; sign of the difference; loss bound; thresholds (point >= -5 pp, bound <= 10 pp); pairing by seed.
7. Equal-visible-input messages compared byte by byte, with their share of all messages. Equal text with different tool arguments is a difference.
8. The shipped arm's records are byte for byte as before.
9. Transport failures abort; a harness fault reruns one item.
10. Tests for each defect and each unasserted specified behaviour.

## 2. Credited from the implementer's report (not repeated)

- Their 27 new tests, the 453-test core set, and the 88-file regression set (9 files fail identically before and after for lack of submodule sources).
- The golden and hash pin tests.

I ran only my own file. The brief limits me to one file, so nothing else was run.

## 3. Tests added (`../C-tg1/tests/test_m87s3_check_tg1.py`; 10 tests, 1.6 s)

| test | class | outcome |
|---|---|---|
| `test_headline_verdict_does_not_pass_when_one_certifying_session_is_a_loss` | reproduces a defect | **FAILS** (headline PASS while s1 is LOSS) |
| `test_equal_text_with_different_tool_arguments_is_a_difference` | preserves an invariant | pass |
| `test_an_item_whose_first_request_reused_cache_voids_either_arm` | preserves an invariant | pass |
| `test_an_apc_invocation_without_a_recorded_pool_reset_is_refused` | preserves an invariant | pass |
| `test_a_shipped_arm_with_an_apc_fact_is_refused_and_an_apc_arm_without_one_too` | preserves an invariant | pass |
| `test_env_tripwire_accepts_exactly_the_apc_environment_and_refuses_a_shipped_one` | new behaviour (also `MLX_VLM_APC_*` is not an arm variable) | pass |
| `test_compare_item_cutoff_and_prompt_mismatch_stop_the_equal_run` | new behaviour | pass |
| `test_a_dnf_slot_scores_zero_even_with_a_passing_row` | new behaviour | pass |
| `test_paired_difference_is_apc_minus_shipped_and_ignores_items_not_in_every_session` | preserves an invariant | pass |
| `test_share_of_messages_counts_every_message_including_items_without_a_transcript` | new behaviour (documents that DNF items are outside the denominator) | pass |

Run: `.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=30 ../C-tg1/tests/test_m87s3_check_tg1.py` gave 1 failed, 9 passed.

## 4. Findings

**F1 (major): the headline verdict pools the two certifying sessions.** `benchmark/bench/m87_s3_tg1.py` (`compare`, `verdict=dict(... paired=paired(bm, am, cert))`; `paired()` over `["s1","s2"]`).
- Spec D 3 says "C173, per session, clustered by item". AGENTS.md says "pair accuracy per session, never pool".
- Reproduced: 40 items; in s1 APC loses 20, in s2 shipped fails those same 20 and APC passes all. Per session, s1 is LOSS (loss bound 65 pp) and s2 is PASS. Pooled delta is 0.0 and the headline says PASS (`../C-tg1/probe1.py`).
- In the planned run: after about 12 GPU hours, a regression confined to one independently loaded session is reported as PASS at the top of the record. The per-session entries under `sessions` do carry their own verdicts, so the information is there, but the operator-facing `verdict.paired` can say PASS.
- The implementer chose pooling on purpose ("Choices taken" 2, because the brief named `paired_session_delta`).
- Fix to list: the headline verdict is PASS only if each certifying session is PASS (or reports both per-session verdicts and the worst one).

**F2 (major, design gap, no test): nothing shows that APC served a request on the APC arm.**
- The only positive evidence is at load: the router and worker environment, the worker argv flags and `/metrics` `server.apc.serial` showing `max_hot` and `memory_limit_bytes`. `m87_s2_served.apc_problems` also reads `/health` `apc_enabled`; this tool does not.
- Nothing at the end of a leg or per invocation reads any served or hit counter. Neither `arm_problems` nor `compare` requires reuse beyond the shipped arm (reused tokens are descriptive only).
- Spec D 1 requires "the worker shows that APC served the request and did not pass it by". If the predictor path (MTP, which this arm uses) or some request type bypasses the serial APC, the arm has the pool configured and idle. It would still count as APC. The goal sentence ("silently ran without APC … must not count") is met for configuration and not for service.
- I could not write a test, because the candidate defines no signal to assert. A cheap one: a worker `/metrics` APC counter delta (stores or hits) per leg, required > 0 on the APC arm. I did not check which counters the fork exposes beyond `health()`.

**F3 (minor): the reset is not gated on `in_flight == 0`.** `chain_ops.apc_reset`. The worker handles the reset as a queued GPU-thread item (`generation.py` `_SerialPoolReset`, handled at collection time). A request still queued but not started, from the previous item's killed agent, would run after the reset and store into the pool. The next item would then start from that state, and the first-request `cache.read == 0` check (`first_request_reuse`) would VOID the leg after the fact. I did not reproduce this; it needs a live worker. Small fix: wait for `in_flight == 0` from `/metrics` before the reset (the chain already does this at its restart path).

**F4 (minor): `compare` refuses the whole comparison on the first problem in either arm.** For example, one shipped item whose first request read cached tokens (`arm_problems` is applied to the shipped arm too). The refusal is intended ("an item starts from no other state"), but its premise, that the shipped arm never reuses across sessions on the first request (C102(b)), is not verified here. If it is false for the shipped worker, a finished 12-hour shipped leg is VOID at `compare`. I could not verify this without data. The dry check `check --cache shipped` on the smoke would show it early; I note it because the smoke's four items may not cover it.

**F5 (minor): the share's denominator excludes items with a DNF in either arm.** The spec says "share of all messages"; `compare_messages` counts only items with rows in both arms. The `not_compared` items are listed. The effect is only descriptive.

**Not verified (unreadable or not run):**
- `~/ws/mlx-serve` was refused by the sandbox, so I did not read the router. The tool's assumptions about the router's worker command line (`--apc-max-hot`, `--apc-memory-limit-gb`) rest on stage 2's usage, not on a check I made.
- The fork (`../impl`, mlx-vlm) checks I did:
  - The `Request completed … session= cached_tokens=` line is written by `record_completion` in `server/generation.py` for requests carrying a `session_id`. `server/openai.py` passes `chat_id` as `session_id` on both call sites, so I expect the APC path to write it, but I did not trace the serial APC path to the call.
  - `POST /v1/cache/reset` exists (`server/app.py`) and answers `{"enabled": true, "status": "cleared"}` or HTTP 409 `declined`, matching what `apc_reset` expects.
  - `/metrics` `server.apc.serial` with `max_hot` and `memory_limit_bytes` matches `apc.py` / `apc_serial.py` `health()`.
- The A4 gate on an APC worker reads the same log line; the implementer left this for the smoke. This is the main open question and fails closed before item one.

## 5. Defects I could not reproduce

- "Anything but the cache differs between arms": the plan splits each invocation per item, keeping the phase, order and `seed_base`. Seeds come from `seed_base` and the item name, not the position in the invocation (`fake_probe`, `rowschema.sample_seed`), so pairing holds. `compare` also refuses differing `sampler_seed`. What does differ is wall time, which is descriptive (each invocation pays a probe start and a reset). I found no other difference.
- Resume on APC without `--cache apc`: the config differs, so the chain refuses (fail-closed). If it did not, `apc_reset` raises on a shipped ops object. I read this and did not run it.
- The shipped arm's records: `--cache` is suppressed from the namespace, `cache` is absent from the chain config, and `cache_fact_problems("shipped", …, strict=False)` is tolerant of absent facts. I read this and relied on the implementer's golden and hash tests, which I did not rerun.
- Equal text with different tool arguments: handled (test passes).

## 6. Faults in the implementer's tests

- `test_the_paired_difference_is_apc_minus_shipped_under_the_c173_rule` only pools the two sessions with identical outcomes in both, so it cannot see F1.
- The end-to-end smoke uses an export whose first assistant message is the only one (`EXPORT`), so no test exercises more than one message through the real path. The `first_request_reuse` positive case (reuse > 0) has no end-to-end test; my unit test covers it.
- No test covers a rerun, a DNF, or a missing item in one arm through `compare`. A missing item gives the "different sessions or items" refusal; a DNF gives strict 0 and `not_compared` messages; I checked this by reading and by unit tests, not end to end.

## 7. Verdict

**Fix then merge.** Fixes:
1. F1: the headline verdict must not be PASS when a certifying session is LOSS or UNDECIDED. My failing test is the acceptance check.
2. F2: add a per-leg served-by-APC signal from the worker (a `/metrics` counter delta, required > 0 on the APC arm) to `arm_problems` or at the barrier. Without it, "must not count if it silently ran without APC" is only met for configuration.
3. F3 (optional, cheap): wait for `in_flight == 0` before the reset.

F4 and F5 need no change; run the shipped smoke through `check` first.
