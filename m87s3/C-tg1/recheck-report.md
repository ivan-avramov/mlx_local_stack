# Re-check report, round 3 of 3: tg1 APC arm, second candidate

Run: `../C-tg1/tests/test_m87s3_check_tg1.py` gives **18 passed in 10.5 s**. That is my 10 round-1 tests (the F1 one now passes) plus 8 new ones. I did not rerun the implementer's tests. I read the fix diff against the fork code in `../impl/mlx_vlm` and ran two probes on the real export, `../C-tg1/probe1.py` and `../C-tg1/probe2.py`.

## 1. Resolved table

| item | status | basis |
|---|---|---|
| F1 pooled headline hides a losing session | resolved | By run: my failing test now passes. `combine`/`decide` give UNDECIDED for a joint PASS with a LOSS session. A smoke, a missing s2 and a missing reload control give `diagnostic` (my test, all three cases, and PASS on a full clean run). `certification.state` is `pending` (test). |
| F2 no proof APC served | resolved by code and unit runs, with one assumption | Counters are read after the reset and after the item. Route lines are read from the log window. A two-request item with no restore is refused (my parametrized test: no bracket, cold only, `live` with restored tokens, counter delta). I checked the fork. `live` (`apc_serial.py:3103`) moves no counter, so the route line is the evidence; it prints `SABLE_APC request=… route=live restored_tokens=<boundary>` (`apc_serial.py:3117`, `dispatch.py:1282`, `print(...)` at 1040–1043), which the `ROUTE_LINE` regex matches. `apc` and `copy` move `exact_hits` and `restored_tokens`, which are in `stats_snapshot` (`apc.py:804–811`). The row-to-bracket binding works: `ScoredSlot.file` is `rec["file"]` (`chain_rows.py:463`). |
| F3 reset not gated on `in_flight == 0` | resolved | Bounded 60 × 2 s poll of `summary.in_flight` (`chain_ops.in_flight`, the existing helper), then abort with no POST. Covered by the implementer's test; I read the code. |
| F4 shipped first-request reuse unverified | open as before | No change was asked; the shipped smoke through `check` answers it. |
| F5 DNF outside the denominator | resolved | A DNF in one arm counts the other arm's requests and lists them (my test: 3 requests, 0 equal-input). |
| Brief 1: same shape, option on the shipped arm | resolved by code | `one_item` drives the plan split; `compare` refuses different shapes first; without the option the namespace and params are unchanged (the implementer's test and the tg1 golden). |
| Brief 5: reasoning, tool error text, real export | resolved | On the real committed export `p586/export.json`: 3 assistant messages, first `cache.read == 0`, reasoning parts present, tool parts read (`probe2.py`, and my test). `request_usage` ids are the export's message ids (`token_turn_gate.complete`), so recorded requests are not double-counted. |
| Brief 6: both registry shas and a "not checked" note | resolved by code | |

## 2. New findings

No blocker. Residuals, none worth stopping the merge:
- **Minor:** `compare` refuses the whole arm if a single item of two or more requests shows nothing restored. This is what the brief asked for. A legitimate two-request item whose second request reads everything again would void the comparison after the long leg. The refusal names the item, so the designer can decide. The smoke is the earliest place this could show.
- **Minor, unverified:** the worker stderr log path (`$SABLE_MODEL_LOG_DIR`, else the router's `TMPDIR/mlx-manager-logs`, then `<model>.log`) rests on stage 1's rule. I could not read the router. The router's `TMPDIR` is `env_base()["TMPDIR"]`, the same environment the router is started with, so the two agree inside the tool. The failure mode is safe: an unreadable log aborts at the reset, and a wrong or empty log makes `check` refuse. Nothing is graded falsely. The APC smoke is the test.
- **Minor:** a worker restart in the middle of an invocation (a shrunk log) aborts the chain instead of retrying the item. It fails closed and resume reruns the item.

Per-item cost does not grow. The bracket stats the log and reads and hashes only the window between the reset and the end of the item.

## 3. Tests added this round (all pass)

| test | class | outcome |
|---|---|---|
| `test_real_committed_export_is_read_by_the_first_request_and_message_readers` | preserves an invariant | pass |
| `test_an_item_of_two_requests_counts_as_apc_only_when_something_was_restored` (4 cases) | new behaviour | pass |
| `test_a_single_request_item_needs_no_restore` | new behaviour | pass |
| `test_verdict_is_diagnostic_for_a_smoke_a_missing_session_or_control_and_pass_only_on_a_full_clean_run` | new behaviour | pass |
| `test_an_item_that_is_a_dnf_in_one_arm_counts_the_other_arms_requests` | new behaviour | pass |

I added no failing tests this round.

## 4. Not checked

- The router (`~/ws/mlx-serve`) was unreadable in round 1 and I did not retry.
- I did not run a live worker. The route-line and counter reading is tested only against stubs and against the fork source.
- Resume after an abort on both arms with one item per invocation: I read that the plan is deterministic and that an invocation without `apc_served` is never validated. I did not run it.

## 5. Verdict

**Merge.** All round-1 majors (F1, F2) and the minor F3 are resolved; I found nothing that could pass something false or waste a long run beyond the fail-closed behaviours listed above. Run the two smokes through `check` before the long legs: the stderr log path and the `live` evidence are the two assumptions only a live worker can confirm.
