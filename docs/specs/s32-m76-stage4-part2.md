# S32-P5 — M76 stage 4 part 2: V vs N16 on A1–A5 / A7, and A8 V − X (four-eyes strict)

v1.7 (designer) — constraint 14 rewritten after design review r1 of this amendment (Sol P1–P4, GLM F1–F5, S1; ledger
`docs/reviews/s32-part2-design/amend14-round1-ledger.md`): rule 6 replaced by same-configuration + same-plan + clean-tree bindings.

v1.6 (designer, S32-P20) — adds constraint 14 (arm refresh: arms run their own worktree's code, so part 2 and part 1's A8
run on new arm commits carrying this build, bound to part 1's by the rule-6 cross-wave proof) and AC11; amends constraints 2, 4
and 10's commit-equality bindings accordingly. Its own four-eyes strict review budget.

v1.5 (designer) — adds constraint 13 (post-harvest scrubs bind; hook exemptions follow every identity's panel namespace) and
AC10; found exporting part 1's panel; not re-reviewed (the change review covers it).

v1.4 (designer) — adds constraint 12 (publication hygiene: S32-P11 username / hostname boundary, S32-P15 probe HOME,
C406 host fingerprint) and AC9; not re-reviewed (the change review, round 3 of 3, covers it).

v1.3 (designer) — verify round 2 of 3 (Sol P1–P16, GLM F1–F12 + N1–N5, S1; ledger `docs/reviews/s32-part2-design/round2-ledger.md`)
adopted / adapted, not re-reviewed: tg2 pair per identity, the A7-PASS trigger, A8 readout states and the overall V eligibility,
the tg2 sites enumerated, the tg2 v8 binding, positives on the identity's reference arm.

v1.2 (designer, C404) — adds A8 (tg2) V − X under part 1's identity (constraint 10, AC7).

v1.1 (designer, C403 / S32-P5) — design review round 1 of 3 (GPT-5.6 Sol P1–P7, GLM 5.2 B1–B6, M1–M8, m1–m3, S1–S2; ledger
`docs/reviews/s32-part2-design/round1-ledger.md`) adopted / adapted, not re-reviewed. Authority: C396 (2) (V ships only if V − X
AND V − N16 both PASS), C400 (2), C401 (1)–(2) (N16 rerun, stage-3 N16 legs not reused), C403 (part 2 the designer's, bias for
quality), S32-P5 (a fresh order-balanced (N16, V) pair). Builds on `docs/specs/s31-m76-stage4.md` (part 1) and
`docs/specs/m76-tq4-certification.md` §7 / §8.

## Goal

Part 1 measures V − X. V (`tq4_attention: m72_v1`) is lossy (C319), so it can replace the shipped X only if it also holds against
the native16 incumbent: V − N16 must PASS on every mechanical axis V − X passed. Part 2 runs the pair (N16, V) — reference N16,
treatment V — on the same axes, items, seeds, blocks, tiers, looks, rules and guards as stage 3's (N16, X) and part 1's (X, V),
under its own names and namespaces, and produces a V − N16 readout beside, never over, stage 3's and part 1's records. Both arms
run fresh, in order-balanced blocks (block 1 N16 → V, block 2 V → N16), so accuracy, speed and latency are each read from
matched-state pairs. Separately (C404), the A8 (tg2) decider V − X runs under part 1's identity, so V meets the agentic bar X
was certified on; it runs only if A7's V − X reads PASS.

## Scope

- `benchmark/bench/p426_plan.py`, `p426_wave1.py`, `p426_wave2.py` (tg1 only), `p426_leg.py`, `p426_freeze.py`, `p426_verify.py`,
  `p426_signals.py`, `p426_panel.py`, `p426_harvest.py`, `p426_receipt.py`, and whatever they import for names / namespaces.
- New tests in `benchmark/bench/tests/s32_part2/`.
- `benchmark/bench/host_env.py` and the harvest scrub (`p426_harvest.py` `Scrub`, `_publish`, the evidence scan) for constraint 12.
- The tg2 path of those modules (`p426_wave2.py` tg2 run / rehearsal / positives, the B8-A8 verifier, the A8 signals / panel) for
  constraint 10.

## Settled constraints (designer)

1. **Identity = (stage, part), one descriptor.** Three run identities exist: stage 3, stage 4 part 1 (built), stage 4 part 2 (this).
   CLI: `--stage 4 --part 2` on every producer and consumer (`--part` valid only with `--stage 4`; absent = part 1; `--part 1`
   = part 1). Records: a new part-2 record carries `{stage: 4, part: 2}`; a part-1 record keeps its bytes (`stage: 4`, no `part`);
   a stage-3 record keeps no `stage`. A part-1 consumer refuses any record carrying `part`; a part-2 consumer refuses a record
   without `part: 2`. Every identity-dependent value — the pair, the tag (`st4` / `st4p2`), leg / tune / attempt / rehearsal
   names and their regexes, namespaces, scratch / rehearsal / review roots, the build, the arm-source worktrees, the frozen-record
   path and its regex, the v8 ↔ Wave 1 binding check, the shipped-entry re-check policy, the noise-floor shape — comes from one
   identity descriptor table in `p426_plan`; no consumer branches on "stage is not 3" or hard-codes `st4`, `(x, v)` or `wave*.st4`.
   Known hard-coded sites today (non-exhaustive; the candidate removes all): `p426_verify.py` `KV_ST4_ATTEMPT_RE` / `KV_ST4_A7` /
   `kv_a7_axis` / `kv_w1_worktrees`; `p426_signals.py` `KV_ST4_FROZEN_REL_RE` / `_kv_build_of`, the `n16_within` noise-floor branch;
   `p426_harvest.py` `_arm_of`, `KV_TG1_REHEARSAL_RE`, `bound = … ns_stage == 4`; `p426_wave2.py` the `st4_v8_wave1_problems` call;
   `p426_plan.py` `stage_of_name`, `_below_workdir`, `stage_worktree_problems`, `KV_STAGES` / `check_stage`; every `--stage`
   `choices=(3, 4)`; the Wave 1 `kv_st4_shipped_recheck` call (it indexes the X registry).
2. **Names and namespaces.** Part 2's tag is `st4p2`: tunes `m76-st4p2-<arm>-…`, attempts `tg1-m76-st4p2-<arm>-<session>.a<n>`,
   rehearsal legs `tg1-m76-st4p2-rehearsal-<role>`, namespaces `benchmark/results/m76/{wave1,wave2,panel}.st4p2/`, readout
   `benchmark/results/m76/st4p2/{B8.json,SIGNALS.md,SIGNALS.json}`, scratch `$STACK_WORKDIR/m76/p426/st4p2/…`, rehearsal scratch
   `$STACK_WORKDIR/m76/p426/rehearsal/st4p2/…`, review scratch, pair dossiers, receipts, evidence-stage dirs. Name / path
   classification is unambiguous (`m76-st4-` never matches `m76-st4p2-`, and the reverse; a classifier matches whole components).
3. **Artifact identity is separate from arm-source identity.** Part 2 runs the part-1 arm worktrees
   `$STACK_WORKDIR/worktrees/m76-st4-{n16,v}` at the part-1 commits (N16 = the base `be4e0fffd`, V `dfe4e19e4`), build s4. A
   worktree path is an arm source, never an artifact identity: the worktree guard accepts exactly the descriptor's arm-source
   roots (part 1 and part 2: `m76-st4-<arm>`); what a leg produces is classified by its names and namespaces only. Rows written
   inside a worktree are identified by their part-2 tune names.
4. **The part-2 freeze binds part 1.** `p426_freeze st4-wave1 --part 2 --part1-frozen <frozen.s4.json> --arm-worktree n16=… x=… v=…`
   writes `$STACK_WORKDIR/m76/p426/st4p2/frozen.s4.json` (exclusive-created, `{stage: 4, part: 2}`) only when: the part-1 record's
   self-hash verifies; part 1's freeze checks (`st4_record_problems` / `st4_freeze_problems`, unchanged) pass on the three live
   part-1 worktrees (n16, x, v; X is needed to re-prove V = X + `m72_v1` and X = the shipped entry); and every arm commit,
   worktree, registry hash and pin equals the part-1 record's. The record holds the part-1 record's sha256 and the run pair
   (n16, v). Only n16 and v legs run.
5. **Pair.** Part 2 allows exactly (n16, v) at every producer and consumer; any other pair under part 2 refuses; part 1 keeps
   allowing only (x, v); stage 3 keeps refusing any pair naming V. tg2 (corpus) pairs per identity: stage 3 exactly (n16, x)
   (unchanged); part 1 exactly (x, v) (constraint 10, reversing part 1's original tg2 refusal of V); part 2 refuses tg2 outright.
6. **Axes and plan.** A1, A2, A3, A4, A5 (Wave 1) and A7 (tg1) with stage 3's items, seeds, blocks, tiers, looks and session set,
   all derived from the same B7 plan and code, never restated. M1 dropped (as part 1), reported `not_run`. The tg1 chain has its
   own rehearsal manifest, v8 (pair-shaped (n16, v), bound to the part-2 Wave 1 record's n16 / v commits and to the reference arm's
   (N16 base) quiet-box suite receipt) and pilot amendment.
7. **Foreign inputs are typed.** Exactly two part-1 artifacts may enter part 2: the part-1 Wave 1 frozen record (at the part-2
   freeze, constraint 4) and part 1's committed readout `benchmark/results/m76/st4/SIGNALS.json` (at the part-2 signals, constraint
   8). Every other cross-identity input (B8, frozen, v8, amendment, rows, attempts, dossiers, receipts) refuses in both directions;
   an output path resolving into another identity's namespace refuses (never overwrites).
8. **Readout.** B8 / signals / panel compute V − N16 with the stage-3 rule (B7 `axis_verdict`, same α / looks), labelled
   "V − N16"; the reference within-arm noise diagnostic under the role-key shape (`reference_arm`, `reference_within`) for every
   stage-4 identity (stage 3 keeps `n16_within`); the C173 loss bound reported. The part-2 SIGNALS reads part 1's SIGNALS.json
   (must be tracked and unmodified in the checkout; else a reason) and records `part1 = {path, sha256, label}` plus, per axis,
   `axes.<AX>.part1 = {verdict, loss_bound_pp, look}` beside the V − N16 verdict, and `axes.<AX>.c396 =` one of: `PASS` (both
   verdicts exactly PASS), `BLOCKED: <reason>` (either side LOSS, UNDECIDED, pending, absent or not a PASS), for the mechanical
   axes A1, A5, A7; panel-only axes (A2, A3, A4) show `part1.verdict = "panel only"` and no `c396`; M1 shows `not_run`. The
   part-2 readout never recomputes or alters part 1. Its output is a pure function of its inputs (part 1's SIGNALS bytes
   included): regenerating with the same inputs is byte-identical; a changed part-1 SIGNALS changes the recorded sha256 and is
   visible, never silent.
9. All existing guards apply unchanged (pair gate, receipts, fingerprints, harvest, PII, env-stripped launchers, M50) except the
   worktree guard's arm-source rule (constraint 3).
10. **A8 (tg2) V − X (C404), under part 1's identity.** The pair (x, v) on tg2 runs exactly as stage 3's A8 decider ran (N16, X)
    on the C397 identity: the same carrier, items, languages, seeds, session set (pilot pair, s1 / s2 / reload), the sizing
    re-check, the B7 A8 rule and α* (C336), the C392 per-language flags, the S29 / S30 accounting (kill-boundary, runaway), the
    S31-P6 measured grader image — all derived from the same plan and code, never restated. Reference X, treatment V: positives
    run on X; the v8 is pair-shaped (x, v), bound to the part-1 Wave 1 record's x / v commits and to the X arm's quiet-box suite
    receipt. Its artifacts belong to part 1's identity under a tg2 namespace distinct from part 1's tg1 one and from stage 3's
    tg2 one: attempts `tg2-m76-st4-<arm>-<session>.a<n>`, namespace `benchmark/results/m76/wave2.tg2.st4/`, scratch and rehearsal
    scratch below `$STACK_WORKDIR/m76/p426/st4/` (or the chain's rehearsal root's `st4` component), readout
    `benchmark/results/m76/st4/B8-A8.json`, panel members in `panel.st4`. Part 1's signals with `--b8-a8` add the A8 section and
    flags as stage 3's do; without it, part 1's committed readout regenerates byte-identically. tg2 under stage 3 keeps refusing
    V; tg2 under part 2 refuses (no V − N16 on A8, C404). In part 2's readout A8 shows `part1.verdict` with
    `c396 = "V − X only (C404)"`; it never blocks or passes A1 / A5 / A7.
    - **Trigger (C404).** The part-1 tg2 v8 (the first A8 record) refuses unless part 1's committed, unmodified
      `benchmark/results/m76/st4/SIGNALS.json` shows A7's V − X verdict exactly PASS; the v8 records that file's path and sha256.
      The positives and rehearsal records may precede it; nothing after the v8 runs without it, resume included.
    - **Bindings.** The tg2 v8 refuses unless its x / v commits equal the part-1 Wave 1 record's and its suite receipt is a PASS
      receipt for the X arm commit (as the tg1 v8 binds the reference arm's).
    - **Positives** run on the identity's reference arm (X under part 1; N16 under stage 3, unchanged). The transfer pins
      (`TRANSFER_REFERENCE_SHA256`, `CANCEL_PATH_SHA256`, C366) are code-identity pins, unchanged. The grader image is one pin
      shared by every identity (S31-P6 measured), not identity-keyed.
    - **Known tg2 sites** (non-exhaustive; every identity-dependent value comes from the descriptor): `p426_freeze.py` `TG2_PAIR`,
      `check_tg2_pair`, `cmd_v8_tg2`, the tg2 amendment; `p426_wave2.py` `TG2_NAMESPACE`, the `kv_tg2_legs` pair check, the corpus
      namespace selection, `check_positives_args`; `p426_verify.py` `KV_AXES["A8"]`, `A8_NS`, `verify_a8_kv`'s `ref, test =
      TG2_PAIR`, `main`'s stage-4 early return and its `pair == TG2_PAIR` gate; `p426_signals.py` `compute_kv`'s stage-4 `b8_a8`
      refusal and the `--b8-a8` stage refusal in `main`; `p426_panel.py` the two stage-4 A8-member refusals.
    - **Readout states.** Part 1's A8 section is one of: `not run (A7 V − X not PASS)`, `pending` (no B8-A8), `incomplete` (as
      stage 3's), or the B7 verdict. In part 2's readout `axes.A8.part1.verdict` carries that state (the committed part-1 SIGNALS
      has no A8 section → `pending`).
11. **Overall V eligibility.** Part 2's readout records `v_eligible` = `PASS` only when A1, A5 and A7 each have `c396 = PASS` AND
    part 1's A8 V − X verdict is exactly PASS; else `BLOCKED: <every reason>`. It never changes an axis's own state. A PASS is
    still only the designer's input to the operator's V call (no panel or flag is overridden).
12. **Publication hygiene (S32-P11, S32-P15, C406).** Part 2 and A8 publish many new agent transcripts; three defects seen in
    part 1's are fixed first, for every identity (stage 3 included; committed records are not re-harvested):
    - **Username / hostname in escaped text.** After the harvest, no published file (main or evidence) contains the box username
      or a configured hostname anywhere it is not part of a longer ASCII letter / digit run — in any escaping the file uses (raw
      text, JSON-escaped `\n` / `\t` / `\r` / `\uXXXX`, nested JSON strings) and after any separator (`-`, `_`, `.`, `/`). Today
      `Scrub.text` matches on the raw text with a `[\w.-]` lookbehind, so a name right after a JSON `\n` escape survives (an agent's
      `ps` output did) and so does one after `-` (`pytest-of-<user>` in temp paths, public evidence of 2026-10-30); and a
      valid-UTF-8 file gets no residual-marker check. Both close:
      the scrub replaces such a token (`<user>` / `localhost`, as now), and a token the scrub could not remove is a refusal kind
      for `main` and a review item for `evidence`, as the existing kinds are.
    - **The probe's sandbox HOME.** Published text names the probe's own HOME (`$STACK_WORKDIR/opencode-probe-v2/run-<id>/home`,
      with or without the `$STACK_WORKDIR/` prefix) as the placeholder `$PROBE_HOME`, so tool output such as `go env` publishes
      without tripping the `/home/<name>/` PII rule (no change to that rule).
    - **Host fingerprint (C406).** `bench.host_env` records `/usr/local/bin` (every entry not under Homebrew's prefix) as
      `{count, sha256}` of its sorted `name -> target` lines, never the names; `/opt/homebrew/bin` stays listed. Change detection
      is kept: a changed set changes the record and `diff()` names the directory and the counts (never an entry). Every consumer
      of the fingerprint (Wave 2 / tg2 sequencers, positives, host-env checks) reads the new shape; a recorded baseline of the
      old shape compared to a new one is reported as a shape change, never as host drift.

13. **Evidence consumers and hooks follow the identity descriptor (found exporting part 1's panel, 2026-12-02).**
    - **Post-harvest scrubs bind.** A consumer that verifies published evidence bytes against a row's raw sha (`p426_panel`'s A7 /
      A8 events binding; any other such check) accepts, besides the attempt's HARVEST record, a chain through the evidence
      branch's `SCRUB_MANIFEST.json` at the same `--evidence-ref`: HARVEST `published_sha256` == the manifest entry's
      `orig_sha256` (keyed by the published path) and the manifest entry's `sha256` == the bytes read; anything else refuses as
      today. (Part 1's A7-s3 member refuses today because the v-s3 go/ledger events were scrubbed after the harvest, S32-P11 /
      S32-P14 / S32-P15.)
    - **Hook exemptions.** The data exemptions of `bench.modelnames` and `bench.piicheck` for frozen panel packets, verdicts and
      member `FROZEN.json` / `manifest.jsonl` cover every identity's panel namespace (`m76/panel/`, `m76/panel.st4/`,
      `m76/panel.st4p2/`), exactly the shapes they cover for `m76/panel/` today; nothing else widens.

14. **Arm refresh (S32-P20; v1.7 after design review r1 of this amendment).** A leg / chain runs with its arm worktree's own code
    (`cwd=<arm>/benchmark`, the worktree's `run_tg{1,2}_chain.py`), so part 2 and part 1's A8 run on **refreshed arm commits**
    carrying this build: N16' = the commit the run starts from (`main` with the build) with only this entry's `kv_bits` set to 0
    and `tq4_attention` removed; X' / V' its one-edit siblings (the existing stage-4 arm builder), in the canonical worktrees
    `$STACK_WORKDIR/worktrees/m76-st4-<arm>` (part 1's commits stay reachable on renamed branches). Comparability argument: within
    each comparison both arms are siblings on one base commit, so they run identical harness code (as part 1's did); what links a
    refreshed family to part 1 is (a) the same served configuration and (b) the same pre-registered measurement — not the same
    harness bytes, which this build changes by construction. So the binding that replaced commit equality is, per refreshed arm:
    - **Same served configuration:** the arm's registry entry canonical hash equals part 1's same-role arm (N16 / X / V as recorded);
      every top-level `main_models.yaml` key other than `models` equal; the `src/mlx-vlm` / `src/mlx-serve` gitlinks and build s4
      pins equal; `uv.lock` and `benchmark/requirements-bench.lock` sha256 equal; a full environment manifest of each venv the run
      executes (`.venv`, `.venv-bench`, and the fork venv the worker uses) — every installed distribution name → version → RECORD
      sha256, the interpreter's realpath and version, and every `.pth` / `sitecustomize` / `usercustomize` file's sha256 — equal to the
      same manifest taken of part 1's arm (recorded at the part-2 freeze from part 1's live worktree before it is moved, and kept in
      the record).
    - **Same pre-registered measurement:** for every Wave 1 axis / block and the tg1 / tg2 sessions, the plan the refreshed code
      derives (item ids, seeds, request argv apart from identity-named paths, timeouts, budgets) equals the plan part 1's records hold
      for the same axis / block / session (stage 3's for A8, which part 1 never ran), compared as data; for A8 additionally the tg2
      carrier, probe code, plugins, draw and grader image shas equal those stage 3's A8 decider recorded (the C397 identity), except
      identity-named paths.
    - **Clean worktrees:** `git status --porcelain --ignored` is empty in each refreshed worktree except an explicit allowlist
      (`.venv/`, `.venv-bench/`, `__pycache__/`, `.pytest_cache/`, the leg rows the harvest moves out), at freeze and at every leg start.
    - **Two validations, never mixed:** part 1's sealed record is re-verified against part 1's own commit objects (by `git`, not live
      worktrees); the refreshed family is validated by the existing stage-4 base / arm rules against its own base (N16' = its
      parent with only the KV delta; X' = the shipped entry; V' = X' + `m72_v1`). The record holds both commit sets and every proof
      field above; any missing or unequal field refuses, naming it.
    Suite receipts bind the refreshed commits (the X' gate for part 1's tg2 v8; the N16' gate for part 2's tg1 v8). Part 1's committed
    records are never rewritten.

## Assumptions

- Stage 3's rules and B7's α per axis transfer to V − N16 unchanged (pre-registered, M76 spec §7 / §8).
- Part 1's worktrees `m76-st4-{n16,x,v}` stay in place until part 2's readout.

## Supported conditions and data

- Committed stage-3 and part-1 records and readouts (must keep verifying / regenerating identically); part-2 records as its
  producers write them.

## Interfaces

- Freeze: `p426_freeze st4-wave1 --part 2 --part1-frozen F --arm-worktree n16=… --arm-worktree x=… --arm-worktree v=… --main-root M
  --out $STACK_WORKDIR/m76/p426/st4p2/frozen.s4.json`; `p426_freeze rehearsal|v8|amend --lever kv --pair n16,v --stage 4 --part 2 …`.
- Sequencers: `p426_wave1 … --lever kv --build s4 --stage 4 --part 2 --pair n16,v --arm-root n16=… --arm-root v=…`;
  `p426_wave2 run|rehearsal … --lever kv --corpus tg1 --pair n16,v --stage 4 --part 2`.
- Consumers: `p426_verify --lever kv all --pair n16,v --stage 4 --part 2 --out benchmark/results/m76/st4p2/B8.json`;
  `p426_signals all --lever kv --stage 4 --part 2 …`; `p426_panel --lever kv kv-export … --stage 4 --part 2`.
- Without `--part`, every command behaves exactly as today (`--stage 4` = part 1; no `--stage` = stage 3).
- Success path: freeze (part 1 verified) → Wave 1 legs named `m76-st4p2-…` harvested into `wave1.st4p2/` → B8 → tg1 rehearsal /
  v8 / pilot / sessions into `wave2.st4p2/` → B8 again → SIGNALS with `part1` / `c396`. Failure path: a part-1 B8 passed as
  `--b8` to the part-2 signals → refused naming the identity; `--part 2 --pair x,v` → refused at parse.

## Acceptance criteria

1. Stage 3 and part 1 unchanged: golden tests regenerate the committed stage-3 `B8.json`, `B8-A8.json`, `SIGNALS*.{json,md}` and
   part 1's `st4/B8.json`, `st4/SIGNALS.{json,md}` byte-identically; committed panel artifacts revalidate unchanged; existing
   suites pass or fail only as on the baseline.
2. The identity descriptor enumerates, per identity, every artifact kind with its path / name builder and identity field; a
   test builds a part-2 Wave 1 + tg1 plan end to end on fixtures and asserts, over that full enumeration, that no part-2 artifact
   equals or resolves into a stage-3 or part-1 one, and the reverse.
3. For every (producer / consumer, input kind) pair the descriptor lists, a cross-identity substitution refuses in both
   directions, except the two typed foreign inputs of constraint 7 (accepted only in their role, refused elsewhere); every pair
   other than (n16, v) under part 2 refuses at every entry point; part 1 still refuses (n16, v); stage 3 still refuses V; tg2 pairs
   per identity as constraint 5 (stage 3 (n16, x), part 1 (x, v), part 2 none), each other combination refused.
4. The part-2 freeze refuses: a part-1 record whose hash does not verify; any arm commit / worktree / registry hash / pin
   differing from it; a part-1 freeze check failing on the live worktrees; and, at v8, a tg1 v8 naming other commits than the
   part-2 Wave 1 record.
5. Block order: block 1 N16 → V, block 2 V → N16 on every Wave 1 axis; tg1 sessions as stage 3's with N16 the reference.
6. B8 / signals / panel on a fixture part-2 record give a "V − N16" readout with the stage-3 rule, the A7 session set, the
   role-key noise diagnostic, `part1` / `c396` as constraint 8. With the committed part-1 SIGNALS (A7 pending) as the fixture, A7's
   `c396` is `BLOCKED` naming the pending V − X; a modified or untracked part-1 SIGNALS is a reason; the committed part-2 B8 /
   SIGNALS (once they exist) regenerate byte-identically.
7. A8 V − X: a part-1 tg2 plan built end to end on fixtures yields attempts, records and paths all distinct from stage 3's tg2 and
   part 1's tg1 (asserted over the descriptor's enumeration); positives refuse any arm but X; the v8 refuses commits other than the
   part-1 Wave 1 record's x / v, a suite receipt not a PASS for the X commit, and a part-1 SIGNALS whose A7 is pending, absent,
   UNDECIDED or LOSS (the committed one, A7 pending, refuses), including on resume; B8-A8 / signals / panel on a fixture (x, v) tg2 record give an A8 V − X section by the stage-3 A8
   rule; the committed stage-3 `B8-A8.json` and A8 signals regenerate byte-identically; tg2 with V refuses under stage 3 and part 2.
8. `v_eligible`: fixtures with A8 PASS / LOSS / UNDECIDED / pending and each A1 / A5 / A7 `c396` state give PASS only for all-PASS,
   else BLOCKED listing every reason; the committed part-1 SIGNALS gives BLOCKED naming A7 and A8 pending.
9. Publication hygiene: a fixture evidence file whose JSON string holds `"…\n<username>  2587 …"` (and the same as a nested
   JSON string, `\t` / `\uXXXX` variants, and `…/T/pytest-of-<username>/pytest-1/…`) publishes with no username token; a residual one the scrub cannot remove refuses
   for `main` and is a review item for `evidence`; a transcript naming `$STACK_WORKDIR/opencode-probe-v2/run-<id>/home/Library/…` <!-- allow-pii-pattern -->
   (and the unprefixed form) publishes as `$PROBE_HOME/Library/…` and passes the PII check; `host_env.fingerprint()` on a fixture
   `/usr/local/bin` holding `jamf -> …` records no entry name, a count and sha256, and an added entry is detected by `diff()`
   without naming it; the existing harvest / host-env suites pass or fail only as on the baseline.

10. Constraint 13: on a fixture evidence ref whose events file was scrubbed after the harvest and recorded in
   `SCRUB_MANIFEST.json`, the A7 packet export binds and succeeds; a manifest entry whose `orig_sha256` differs from HARVEST's
   `published_sha256`, or whose `sha256` differs from the bytes, refuses; with no entry the refusal is today's. The naming / PII
   hooks accept a packet / verdict / FROZEN.json under `m76/panel.st4/A1/…` and `m76/panel.st4p2/…` exactly as under
   `m76/panel/`, and still flag the same content anywhere else.

11. Arm refresh: on fixture repos, the part-2 freeze and the part-1 tg2 v8 accept a refreshed family whose arms differ from part 1's
   only in harness code, and record every proof field; each of these refuses, naming the field: a registry-entry / global / gitlink /
   pin / lock difference; a venv manifest difference (a distribution version, a RECORD sha256 — package bytes changed under the
   same version —, an extra distribution, a `.pth` file, the interpreter); a plan difference (an item, a seed, a timeout, a budget,
   a request argv beyond identity-named paths); for A8, a carrier / probe / plugin / draw / grader-image difference; an untracked
   or ignored file outside the allowlist in a refreshed worktree (e.g. an untracked import hook); a missing proof field; part 1's
   record failing against its own commits. Part 1's committed records regenerate byte-identically.

## Non-goals

- A8 V − N16 (C404: V − X only), M1 for V, any change to the arm builder / F45,
  the verdict rule or α, the chains' runtime.

## Open questions

None.
