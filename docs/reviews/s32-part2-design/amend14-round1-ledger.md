# S32-P20 constraint 14 (arm refresh) — design review round 1 of 3 (four-eyes strict, opinion)

Material: spec v1.6 + its diff from v1.5, the modules the constraint binds (`p426_verify` `cross_wave`, plan, freeze, sequencers,
leg, tg2 chain, arm builder). Context `briefed`; dispatched 2026-12-02 (`$STACK_WORKDIR/fe-s32d/panel-design/`). Members: GPT-5.6
Sol High — P1–P4; GLM 5.2 High — F1–F5, S1, D1. Both found the central blocker independently.

| Finding | Raised by | Problem | Disposition |
|---|---|---|---|
| A14-1 rule 6 is too narrow | Sol P1; GLM F1, F3, D1 | rule 6 covers only the Wave 1 drivers' `*.py` closure + registry + gitlinks; the leg runner, plan, tg chains, probe, corpus, ids, draws, carrier, plugins, timeouts, grading and harvest all run from the arm and sit outside it — and the refresh changes them by construction, so "no change" is unprovable and AC11's acceptance certified the gap | **adapted**: rule 6 dropped. Comparability is argued per comparison (both arms of a pair are siblings on one base → identical harness), and the link to part 1 is (a) same served configuration and (b) same pre-registered plan compared as DATA (items, seeds, argv, timeouts, budgets; A8: carrier / probe / plugins / draw / grader shas vs stage 3's C397 identity), not code bytes; AC11 rewritten adversarially per category |
| A14-2 nested freeze needs the old commits | Sol P2 | the unchanged part-1 freeze check requires live N16 = the recorded old commit | **adopted**: two validations never mixed — part 1's record against its own commit objects; the refreshed family against its own base by the stage-4 rules |
| A14-3 venv equality is 6 versions | Sol P3; GLM F2 | dist-info versions of 6 packages miss package bytes, transitive deps, locks, `.pth`, interpreter, the fork venv | **adopted**: locks' sha256 + a full manifest (distribution → version → RECORD sha256, interpreter, startup files) of every executed venv incl. the fork's |
| A14-4 untracked / ignored files | Sol P4 | the cleanliness checks skip untracked (Wave 1) / ignored files that execute from the worktree | **adopted**: `--ignored` clean except an explicit allowlist, at freeze and every leg start |
| A14-5 rule-6 fields redundant | GLM F4, F5 | `entry_equal` etc. are subsumed by `flag` | **moot** (rule 6 dropped); "globals" defined as every top-level key except `models` |
| A14-6 replayable proof | GLM S1 (scope request) | record hashes, not just flags | **adopted** within the request: the record holds every proof field (manifests, plan data, shas) |
