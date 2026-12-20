# Special-token criterion 2: recertify the certified corpora on CPU

Version 0.3.1 (2026-12-20, designer, session 43; v0.3.1: fix round 2 and the designer's own findings from the real smoke
— see the end of "Change review dispositions"; four-eyes LIGHT — an instrument, off the served data path; v0.2: the
step-back research (GPT-6.2 Sol High, `$STACK_WORKDIR/reviews/s43/recert-research/`) — see "Step-back"; v0.3: the
checker's delivery 1 and the change review round 1 of 3 (GPT-6.2 Sol High, GLM 5.2 High,
`$STACK_WORKDIR/reviews/s43/recert-change-r1/`) — see "Change review dispositions"). Authority: C461 /
C463 (spec `docs/specs/s40-special-token-literals.md` v0.3.2, acceptance criterion 2), C468 (3), L62. Template: the
recertify probe of `benchmark/bench/r1_identity.py` (`recertify_probe`, `recertify_provenance_problems`).

## Goal

Release R1 changes how the served prompt path tokenizes special-token text that arrives inside client messages (C461). Its
settled constraint is that every prompt without such a literal is tokenized exactly as today. The hermetic tests prove it on
synthetic message sets and the served identity run (L62) on 13 fixtures per model; neither covers the prompts our
certifications were measured on. Solving it means: every request body of the committed certified corpora, rebuilt as the
harness sent it, is tokenized both ways by the release's `recertify_request` for every served model; every body without a
literal gives identical ids, and the bodies with a literal are listed with what they quote — so the picks' certifications
carry over to the bump on their own prompts, or the affected items are named for targeted recertification.

## Scope

New module `benchmark/bench/stl_recert.py` (CLI `build`, `run`, `report`) and its mocked tests; additive changes to the harness
modules it reuses only, their behaviour and tests unchanged. CPU only: no router, no weights, no GPU.

### Models

Every model the shipped registry serves (`main_models.yaml` `models` plus `task_model`; today six). Each model's directory is
its local Hugging Face snapshot as the served worker resolves it — offline, under the served launcher's cache settings
(`HF_HOME` as the arm's launch sets it), never the driver's own — and never a download; a missing or incomplete snapshot (no
`config.json`, tokenizer or template file) refuses that model (L56). Model names map to record file names one-to-one and
collision-free (registry names may contain `/`).

### Corpora (each body rebuilt by the harness's own builder; `exact` / `approximate` recorded per corpus)

1. **Text benches, every item:** every bench of `benchmarks.SPECS` except `visionqa` whose items load offline from the local
   caches (Math500, AIME, HumanEval+, MBPP+, IFEval, cjudge; GPQA if its gated cache is present; LiveCodeBench `release_v5`
   is listed as not covered while its prompt corpus is not on this box — an operator call),
   all items, each body as `generate.item_request` / `client.probe` build it for that model with `params_for(model,
   profile="deployed")` and the seed `rowschema.sample_seed` gives it. A bench that does not load is listed with the reason,
   never silently dropped. Superset of every certified subset (the M76 `ids.json` Math500 / cjudge items, the funnel's
   HumanEval+ / MBPP+ axes, the identity fixtures); the record marks the M76 frozen ids.
2. **M76 A4 reasoning depth:** the 7 request seeds of `ids.json` `axes.reasoning`, built by `reasoning.build_vartrack` at the
   rung's size; `approximate` (only "cpt=4.61" is logged): fresh long-context regression fixtures, not the historical bodies.
3. **M76 A5 long context:** every item of `ids.json` `axes.longctx` (120 + 2 smoke) by `m76_ids.prompt_messages` with the
   recorded calibration (`budget_inputs`); `exact`.
4. **C89 depth:** the 25 retrieval + 39 reasoning requests and the calibration request of
   `benchmark/results/m43_c89_depth_20260914.json`, with its recorded params; a body is `exact` only when it reproduces the
   row's recorded sha256 of the sent request bytes, for the model that sent it; the same messages run on the other models as
   `approximate` (substituted); unresolved mismatches are `approximate` and counted.
5. **Served identity fixtures:** every text fixture body of `$STACK_WORKDIR/r1id/cert2/fixtures.json` (`exact`: the bodies as
   sent).
6. **tg1 / tg2 agentic sessions.** The request bodies were never captured (the exports are processed transcripts: no
   system prompt, no tool schemas, tool results as rendered text), so no session body is `exact`. (a) **Scan, every export:**
   every unique opencode v2 export (the unscrubbed `$STACK_WORKDIR/opencode_transcripts/` copies first, the `evidence`
   branch's scrubbed copies for the rest, read with `git show`, never a checkout) — every user text, reasoning text, tool
   input and tool result string — with the literal scan of the model that ran the session: "observed transcript literals" per
   export, or "none observed in the export". Both sources are required on a full run; an unavailable or unreadable source
   is ERROR, never a note. A file or blob that cannot be read is a scan error (ERROR); one whose bytes read but whose
   recorded content is empty, not valid JSON or not an opencode v2 export is a recorded-broken export — listed and counted,
   never ERROR (a recorded fact the instrument cannot change). The 60 sampled exports are drawn only from exports whose
   first assistant turn calls a tool (all three slots exist; a byte-identical slot is `same_as`, counted, reusing the
   comparison); a smoke scans every export it samples. (b) **Shapes, a seeded-random sample (`approximate`, diagnostic):** 60 exports
   (stratified by tg1 / tg2), three bodies each — the first request, the continuation after the first tool results, the final
   request — with call / result links and order kept, assistant `reasoning_content` and structured `tool_calls`, thinking as
   the run's config sent it; system prompt and tools omitted. Recorded residual: the installed opencode 2.5.1 binary
   contains no special-token spelling, which does not establish their absence from runtime inputs (workspace instruction
   files, environment text) or from the opencode versions that recorded earlier sessions.
7. **Vision (M76 A3, the identity `visionqa` fixtures):** media bodies, which `recertify_request` refuses; counted and listed
   as not reconstructed (criterion 1(d) and the served identity run cover media).

### Two releases, each on its own code

`recertify_request`'s `today_ids` is the release's emulation of 4cd6fd40 inside the new code (it shares the new schema,
normaliser, tool policy, template call and `prepare_inputs`), so a regression in shared code would agree with itself. The
driver therefore compares two independent sides, full id sequences (never counts):

- **`today`** — a thin stack-owned extractor run in `$STACK_WORKDIR/r1id/arms3/today` (stack `c091185cc`, `mlx-vlm`
  `4cd6fd40`, `mlx-serve` `19159d1`), calling only that release's own functions in the order its chat-completions endpoint
  calls them (request schema, message normaliser with its thinking strip, instruction merge, effective-input check, tool-choice
  policy, `_build_gen_args` and its template kwargs, plus `get_cache_alignment_kwargs()` in prefix mode, `apply_chat_template`,
  `prepare_inputs` with the served `add_special_tokens`), returning the final logical input ids (spec criterion 2c). Its
  mirror of 4cd6fd40's endpoint is cited line by line in its docstring.
- **`r1`** — `recertify_request(body, model_dir, prefix_policy=…)`'s `new_ids` in `$STACK_WORKDIR/r1id/arms3/r1` (`mlx-vlm`
  `8432dd56`, `mlx-serve` `1b1c4fe`). Its `today_ids` are kept as a diagnostic: `emulation_agrees` = they equal the `today`
  side's ids.

Each body runs in **both prefix modes** (`prefix_policy` false and true): the served session-cache path (the bench routers'
and the daily driver's mode, APC off) adds the cache-alignment template kwargs, the stateless path does not. Each side is one
long-lived subprocess per (arm, model) in that arm's own interpreter, override variables cleared, cwd the arm, as
`recertify_probe` does, fed bodies as JSON lines (bodies run to ≈ 240K tokens), returning the ids; the driver compares in
memory and stores digests. Provenance per side, checked before the first body: every imported `mlx_vlm` module file inside
that arm's `src/mlx-vlm`, the checkout's HEAD the stated sha and clean, the interpreter prefix the arm's `.venv`; per model the
snapshot path and the sha256 of its tokenizer, template and processor config files, equal across the two sides. Processes may
run in parallel.

## The literal test (independent of the encoder under test)

A body is **literal-free** when no client string of it — every message content string, tool-call name and argument value,
tool schema string, `reasoning_content` — contains, as a substring, any spelling of the model's added vocabulary read
directly from its snapshot's `tokenizer.json` (`added_tokens`) and `tokenizer_config.json` (`added_tokens_decoder`), nor any
thinking-marker spelling of any registry family (C466), nor any media spelling of its processor's config. The scan reads the
body as the client sent it (before any strip), must not call `mlx_vlm.prompt_provenance`, and is checked against hand-labelled
fixtures per model: a literal in client text, a thinking marker the strip removes before rendering, a literal in a tool-call
argument, and clean text whose template still emits control tokens (literal-free). Three results stay separate: source
literal (this scan), encoder `affected`, ids changed; equality never depends on the scan.

## Per-body record and verdicts

Per (model, corpus, item, body kind, prefix mode): the body's sha256, each side's id count and sha256 (never the ids), the
index of the first differing id and the nearest literal offset, `identical`, `emulation_agrees`, `affected`,
`thinking_literal`, `normalisation_differs`, each side's rejection, `profile`, the literal scan's spellings with counts, and
`historical` (a committed result row of that model carries that item id). Per model:

- **PASS** — every literal-free body has two successful id sequences, equal, in both modes, and is not `affected`; no body
  errored; every expected body of the manifest ran (counts per corpus against the corpus's stated size).
- **FAIL** — a literal-free body whose sequences differ, or that only one side rejects, or that is `affected` (the two literal
  tests disagree): listed first, in any corpus (`approximate` ones included — a clean-prompt change is a change).
- **ERROR** — the model refused (snapshot, provenance, validation), a body raised (any exception in building, scanning or
  running a body becomes that body's error record), or bodies are missing against each corpus's stated size (text benches:
  the loaded item counts, a required bench that does not load is missing; A4 7; A5 122; C89 65; identity: the fixture file's
  text fixtures; tg: 60 sampled exports × 3, and both export sources); never a pass. A literal-free body whose `affected` is
  not exactly `false` is not a pass.

Listed per model, never counted as passes: bodies with a literal (corpus, item, spellings, changed or not, first difference vs
literal offset — a difference before the first literal is flagged for the designer), bodies both sides reject, media bodies,
bodies with `emulation_agrees` false. The verified claim is stated as: every literal-free body of the `exact` corpora has
identical input ids on both releases; `approximate` corpora are regression evidence. Expected listing (spec criterion 2): the
identity `quoted` fixture; transcript literals in a few agentic sessions (model-emitted `<tool_call>` text).

## Instrument validation (per model, in the same subprocess, before its corpora)

- Known negative: a short clean text body → identical, not affected, literal-free.
- Known positive: a user message quoting the model's own chat-turn opener and closer → literal found, affected, not identical.
- Served anchor (a length bridge only — the chat API returns no ids): the served records must name the same fork pins as
  the two sides (`today` `4cd6fd40` / `19159d1`, `r1` `8432dd56` / `1b1c4fe`); for every text fixture of the identity run, the
  prefix-mode id counts of the `today` / `r1` sides equal the served `prompt_tokens` of arm `today` / `r1` in the L62 records
  (`r1id/cert2/full-*-<model>.json`; the served runs used the session cache, APC off). Missing records refuse (`run
  --no-served-anchor` exists only for the smoke, labelled). The bridge from these CPU sides to the served ids is unverified
  beyond length; the readout says so.

A model whose validation fails is ERROR.

## Outputs

Records under `benchmark/results/r1/recert/s43/`: per model a JSON-lines file of per-body records, `verdict.json` (per model:
verdict, counts per corpus and kind, the listings, the provenance block, instrument version = stack commit), and a generated
readout `RECERT.md` (`report` regenerates it from the records; never hand-edited). Bodies are not committed (the public
corpora regenerate; tg bodies carry paths): digests only. No absolute home paths in any record (portable paths as in
`r1_identity`).

## CLI and exit codes

`run` builds and runs; `--models`, `--corpora`, `--limit N` (a seeded-random N per corpus: the smoke, labelled, never a
verdict), `--jobs`. A run over a subset of models or corpora is PARTIAL (labelled, never the certifying verdict). Sha
overrides are diagnostic only (labelled, never certifying). `report` recomputes every count, listing and verdict from the
records; the readout states the identity claim only for models with a certifying PASS. Exit 0 all PASS; 3 a FAIL; 2 a
refusal or ERROR; 7 a smoke or PARTIAL. No worker's argv carries a `chain_ops.BUSY` string (the stack's stop sweep and busy
censuses match them), and workers never write into the arm worktrees (no bytecode). Progress lines a watcher reads (model,
corpus, done / total, rate) and a watch line every five minutes (AGENTS: progress, ETA vs estimate, errors).

## Acceptance criteria

1. Mocked tests (no model, no subprocess of a real arm): the verdict rules above on synthetic records (incl. two equal
   rejections never a pass, a one-side rejection, a missing body); the literal scan
   finds spellings in every client-string field (incl. tool-call arguments, tool schemas, `reasoning_content`) and nothing in
   template-only text; the export reconstruction yields the stated messages from a fixture export; provenance refusals (module
   outside the arm, wrong HEAD, dirty checkout, wrong interpreter, snapshot files differing between the sides); a missing
   snapshot refuses; the exit codes.
2. Real-tokenizer tests that load only a tokenizer and template from the local snapshot (skipped with a reason when absent):
   the hand-labelled literal fixtures per served model; the `today` extractor on 4cd6fd40 and `recertify_request` on
   `8432dd56` give equal ids for a clean text, tool-call and multi-turn reasoning body in both prefix modes, and different
   ids for a quoting body, plus a multi-turn reasoning history on a model whose template renders the two prefix modes
   differently (`Qwen3.6-27B-Opus-Distill-OptiQ-4bit`): each mode's render is the expected one and ids are equal across
   releases within each mode (run by the designer in the arm environments; the implementer's copy may not have them).
3. The driver's smoke on this box (designer): `--limit 3` over every corpus for V and the task model; `emulation_agrees` on
   every smoke body.
4. The full run: every served model, every corpus.

## Regression set

`benchmark/bench/tests/test_r1_identity*.py`, the tests of every harness module changed.

## Non-goals

Media reconstruction; capturing opencode's real request bodies (side queue: capture every request body at server ingress in
future agentic runs, with the resolved model and settings, so later releases replay them); any served run; changing the fork.

## Step-back (research, GPT-6.2 Sol High; designer's dispositions)

Adopted: two releases each on its own code (the emulated `today_ids` shares the candidate's code); full id sequences, not
counts; served prompt_tokens as a length bridge only, said so; the literal scan before any strip, independent, with
hand-labelled fixtures, three results kept separate and equality never conditioned on the scan; two equal rejections never a
pass, missing bodies counted against the manifest; C89's request hashes as the acceptance of `exact`; A4 regenerated as fresh
fixtures, not historical; vision excluded from the CPU claim; agentic sessions scanned in full, shapes only on a small sample
as diagnostics, capture at ingress for the future. Adapted: the model matrix — the full cross-product runs (cheap on CPU), and
each cell records `historical` from the committed rows instead of running only historical cells. Found from Sol's prefix
question: the served session-cache path renders with the cache-alignment kwargs, so both prefix modes run.

## Change review dispositions (checker delivery 1; panel round 1 of 3: S = Sol, G = GLM)

Adopted (one fix round): missing bodies against stated sizes (checker 1); `affected` not exactly false is not a pass
(checker 2); `emulation_agrees` false never counted (checker 3); every exception on a body path an ERROR record — manifest,
run, tg scan (checker 4, G1, G2); a partial run PARTIAL (checker 5); the sides' reported thinking markers merged into the scan
(checker 6); no bytecode in the arms (checker 7); no BUSY string in a worker's argv (designer: a worker passed its source via
`-c` and the identity chain's stop sweep killed it); collision-free record names for `/` model ids (S blocker); the served
anchor pinned to the stated forks, sha overrides diagnostic (S major); snapshots resolved under the served cache settings
(S major); both tg export sources required (S major); C89 `exact` only for the model that sent it (S minor); `report`
recomputes counts and states the claim only for PASS models (S minor); the prefix-mode real test on
`Qwen3.6-27B-Opus-Distill-OptiQ-4bit` (S minor). Declined: the refusal of a model whose two add-special-tokens rules differ
(checker 8) — safe, none served (residual).

Fix round 2 (panel round 2: Sol's partial items 1, 4, 12, 14 and the `report` order major; GLM nothing of substance):
adopted, item 1 adapted (sample only tool-calling exports rather than counting a missing continuation as an error). The
designer's own, from the real smoke (P9): four historical exports are recorded broken (two empty and one cut at 64 KiB in
the workdir, one empty `evidence` blob) — listed, never ERROR; a smoke's tg scan now covers its sample. Checker delivery 3
finding 1: a parseable non-v2 file named like an export is listed with the broken exports. LiveCodeBench is listed as not
covered (its `lcb_runner` dependency is unlocked and its dataset ≈ 10 GB; one shortlist model's historical rows), pending
the operator.
