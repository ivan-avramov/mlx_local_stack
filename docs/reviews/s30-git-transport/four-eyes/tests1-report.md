I wrote 142 tests and ran them on the baseline: 56 fail and 86 pass. Every failure is a `[FIX]` test, and no `[INV]` test fails.

## Files
- `benchmark/bench/tests/s30a_frozen/__init__.py` (empty)
- `benchmark/bench/tests/s30a_frozen/test_git_transport_identity.py`

Command run from `benchmark/`: `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider bench/tests/s30a_frozen`. All tests use the public `Gate.check`, `Gate.review_emails`, `H.Scrub` and the existing `T9.World(...).harvest(emails=(OP,))`. `OP` is `op.erator@opcorp.io`. The tests call no private helpers.

## Tests, class and baseline outcome

| Test | Class | Cases | Baseline |
|---|---|---|---|
| `test_fix_transport_identity_in_main_file_is_not_an_email_refusal` | FIX (crit. 1) | 19 | all fail |
| `test_fix_transport_literal_passes_with_data_unchanged_and_no_kinds` | FIX | 1 | fail |
| `test_fix_transport_identity_in_non_utf8_main_file` | FIX | 1 | fail |
| `test_fix_transport_identity_in_long_line_main_file` | FIX | 1 | fail |
| `test_fix_two_transport_identities_in_one_file` | FIX | 1 | fail |
| `test_fix_transport_identity_not_in_review_list` (crit. 5) | FIX | 19 | all fail |
| `test_fix_transport_only_sources_do_not_create_review_entry` | FIX | 1 | fail |
| `test_fix_review_list_format_and_sources_with_transport_present` | FIX | 1 | fail |
| `test_fix_evidence_lists_only_the_personal_address` (crit. 3) | FIX | 1 | fail |
| `test_fix_harvest_of_main_record_with_transport_identity_is_valid` | FIX | 9 | all fail |
| `test_fix_harvest_evidence_file_with_transport_has_empty_review` | FIX | 1 | fail |
| `test_fix_harvest_evidence_file_with_transport_and_personal_lists_one` | FIX | 1 | fail |
| `test_inv_personal_address_in_main_file_refuses` (crit. 2) | INV | 16 | pass |
| `test_inv_personal_address_refusal_does_not_echo_it` | INV | 1 | pass |
| `test_inv_transport_plus_personal_address_still_refuses_in_main` (crit. 3) | INV | 19 | pass |
| `test_inv_personal_address_before_transport_refuses` | INV | 1 | pass |
| `test_inv_bare_git_address_next_to_transport_still_refuses` | INV | 1 | pass |
| `test_inv_same_host_transport_and_bare_address_in_one_file` | INV | 1 | pass |
| `test_inv_operator_identity_refuses_everywhere` (crit. 4: 7 shapes × main/evidence) | INV | 14 | pass |
| `test_inv_any_operator_local_part_refuses` | INV | 3 | pass |
| `test_inv_operator_transport_with_non_operator_transport_still_refuses` | INV | 1 | pass |
| `test_inv_foreign_transport_host_is_not_operator` | INV | 1 | pass |
| `test_inv_operator_transport_never_enters_review_list` | INV | 1 | pass |
| `test_inv_personal_address_is_in_review_list` (crit. 5) | INV | 16 | pass |
| `test_inv_review_list_format_and_sources_unchanged` | INV | 1 | pass |
| `test_inv_evidence_file_never_refuses_for_foreign_addresses` | INV | 1 | pass |
| `test_inv_reserved_names_stay_allowed_in_main` | INV | 1 | pass |
| `test_inv_default_dest_lists_personal_address` | INV | 1 | pass |
| `test_inv_harvest_of_main_record_with_personal_address_fails` | INV | 4 | pass |
| `test_inv_harvest_with_transport_and_personal_address_fails` | INV | 1 | pass |
| `test_inv_harvest_with_operator_transport_fails` | INV | 2 | pass |

I wrote no `[NEW]` tests. All the fix behaviour is a change to existing behaviour, so I classed it `[FIX]`.

## Ambiguities and untestable points
- **Operator transport shapes in `test_inv_operator_identity_refuses_everywhere`:** they pass on the baseline only because the scanner surfaces them today, so the tests act as a guard against the implementer suppressing them early.
- **JSON-escape cases:** the `\n`, `\t`, `\r`, ` `, `\b`, `\f`, `\"`, `\\`, `\/` and `\uXXXX` cases are tested at `Gate.check` and review-list level only. In the `World` harvest I included only the `\n`, `\t`, `\r` and space cases, because `put_main` serialises the value with `json.dumps`. I did not add harvest tests for the other escapes.
- **Spec gap on `git@<host>` followed by `:`:** `git@github.com:80` or a `git@host:` with no path is shaped like scp syntax. The spec says "immediately followed by `:`", and I did not probe it.
- **Spec gap on a bare address inside a URL:** `https://git@host/` is not "URL userinfo" in the spec's sense, because it is not a transport scheme. The spec says "preceded by `://`" without limiting the scheme, so I left it untested.
- **Criterion 6 and 7:** I did not run the existing suites. Criterion 7 is the designer's check on the real `positives.json`.
- **Criterion 2, `git@corp.io.`:** I read it as "the trailing `.` is not part of the address". The baseline treats it as an address, so the case passes.
- **Non-UTF-8 test:** it checks only that no `email` kind appears. It does not check the `pii_marker` interaction.
