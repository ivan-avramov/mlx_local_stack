# S32-P24 — a suite receipt binds the code that runs, not a commit sha (four-eyes light)

v1.1 (designer): the allowed classes add `README.md` and result data (minus the legs' input files) — the real receipt commit C
(`37da99ce4`, the arms' base + one test-only fix + the data / docs committed since) differs from the arms in those.

v1.0 (designer, under C394 / C403 / C409). Authority: P609 (the v8's stack suite receipt), S32-P20 / constraint 14 (refreshed arms).

## Goal

A tg1 / tg2 v8 requires a PASS stack-gate receipt for exactly its reference arm's commit (`p426_freeze.suite_receipt_problems`). The
receipt is meant to prove that the harness code the legs run passed the suite. Two facts break that on this box: (1) an arm commit's
registry deliberately differs from the shipped one, so registry-fact tests (e.g. `test_registry_pick_is_the_certified_kv_mode`)
fail on every non-shipped reference arm (part 2's N16′) by construction; (2) a test-only defect found after the arms were cut (the
`test_p371_chain_rows` allow-list lacks `p426_plan.py`) can only be fixed by moving the arms, which breaks part 2's binding to its
Wave 1 record. Solving it means: a v8 accepts a PASS receipt for a commit whose harness code is identical to the reference arm's,
proven from git and recorded, so the receipt certifies exactly the code that runs.

## Settled constraints (designer)

1. A v8 accepts the receipt when either (a) the receipt is for the reference arm's commit (today's rule, unchanged), or (b) the
   receipt is a PASS for commit C (same repo, current gate policy, sha256 as stated) and `git diff --name-only C <reference head>`
   lists only: `main_models.yaml` with the diff confined to THIS entry's arm delta (its `kv_bits` / `tq4_attention` lines and the
   `# PROVISIONAL M76 arm <arm>` note, nothing else in the file), files under `benchmark/bench/tests/`, files under `docs/`,
   `README.md`, and result data under `benchmark/results/` EXCEPT the files legs read as inputs (`benchmark/results/m76/ids.json`,
   `benchmark/results/p426/wave2/historical_walls.json`; a differing input file refuses, named) —
   and C is an ancestor of `refs/heads/main` or `main` itself. Anything else refuses, naming every other differing path.
2. The v8 records, under (b), the receipt commit C, the reference head, and the full list of differing paths by class.
3. Every consumer that re-checks a v8's receipt (the sequencer's v8 load, B8 / B8-A8) applies the same rule to the recorded fields.
4. Stage 3's and part 1's committed records keep verifying unchanged (they use (a)).

## Acceptance criteria

1. (a) unchanged: the existing receipt tests pass; committed v8 records still verify.
2. (b) accepts: a receipt for C where C differs from the reference head only in the entry's arm delta + tests + docs (fixture repo);
   the record holds C, the head and the classified paths.
3. (b) refuses, naming the path: a harness file differing (e.g. `benchmark/bench/p426_leg.py`), another registry entry or a global
   differing, the entry differing beyond its KV keys / note, C not on `main`, a FAIL receipt, another gate policy, a wrong sha256.
4. The `test_p371_chain_rows` allow-list includes `benchmark/bench/p426_plan.py` with its reason (it hashes chain entry files for the
   constraint-14 plan proof; it reads no chain rows).

## Non-goals

Any change to the gate itself, to which tests run, or to the arms.
