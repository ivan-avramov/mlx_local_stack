# M87 stage 3 — joining rows without the memory peak, then APC certified, measured and given its defaults

Version 0.3 (2026-12-27 UTC, designer, session 46: part A's price corrected from measurements on the real weights, L86; v0.2 had panel round 1 and the step-back applied, ledger at the end; four-eyes STRICT: a cache data path and a certification). Rulings: C506 (scope), C429 / C430 / C434 (settings), C435 (shared prefixes), C172 / C173 (rules).
Umbrella `docs/specs/m87-apc-retire-legacy.md`; stage 2 `docs/specs/s44-m87-s2-parity.md` and its instrument `docs/specs/s45-m87-s2-measure.md`, whose vocabulary holds.
Base: `mlx-vlm` `c978de9a`, `mlx-serve` `370edb48`.

## Goal

After this stage the operator can switch the stack to APC (stage 4) on evidence. Four things are missing today:

- Requests decoded together on a TurboQuant cache are **charged** 3N - 2 full-length caches (L79), about 21 GB for two and 37 GB for three on `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`. Under the 45 GB limit a third waits.
  L79 measured that peak on a small model only. On the real weights the released engine peaks at 14.1 GB for two and 22.2 GB for three (they hold 10.6 and 16.0; L86). So the price is wrong, and nothing in the released engine bounds the peak.
- The first pick is certified on the shipped cache only, and three served chat models never ran on APC.
- APC's effect on speed is not known: during a request it holds MLX's allocator cache at 1 GiB (R6).
- The defaults of `apc_max_hot` and `apc_memory_limit_gb` are guesses, and the README's scenario table is a draft.

## What decoding together is worth today (measured, `benchmark/results/m87/s3/joint-decoding/`)

The operator wants subagents of one user served well. Three requests of 16K tokens, 400 tokens generated each: 192 to 195 s decoded together, 121 to 129 s one after the other. At 2K tokens decoding
together gains little. Joined rows take neither the fast TurboQuant kernels nor the MTP predictor (read in the code; how much each costs is not measured, and the two sides used different endpoints). So the repair (part A) removes a memory cost and makes parallel decoding possible later; it does not make subagents faster.
What helps them in this stage is APC: it keeps several agents' histories warm and shares their common prefix. Part C measures that.

## Part A: joining and leaving without the peak (fork, first)

1. When a row joins or leaves a batch on the TurboQuant cache, the memory held beside the group is at most **one new copy of one layer** for the group's rows, plus temporaries of one row of that layer. The unquantized last layer counts too: it is the largest (1.07 GB per row of 5.3). That holds on the real engine, from before the pending work is drained to the end of the
   first decode step after the change, with the allocator limit in force there. So whoever still refers to the old layers (the incoming batch's cache list, its callers, unevaluated tokens) must let go of them layer by layer too.
2. **Storage never grows past what the rows need.** The group keeps exactly the full-length floor for every row while its positions fit in it. Today a join of nearly full rows allocates up to 1.25 floors per row, and a short row left behind keeps that
   (shown: 2,487 and 2,560 positions under a floor of 2,048); the admission prices one floor.
3. The contents do not change: right after each join or leave, and after the next decode step, each row's used storage, padding, offsets, position index, mask, codecs and next token equal today's; so do the token ids that follow.
4. The admission (`apc_admission.py`) charges what the repaired engine takes on this layout, never less than its measured peak, and not much more. Per row of a group whose widest row needs `w` tokens (prompt plus its token budget):
   - one full-length floor, plus the larger of one row of the largest layer (a join or a leave) and the row's share of a decode step. Joined rows never take the fast kernels (a request alone does, unless it is padded: 0.3 GB at 96K tokens, served, 2026-12-27): a step of joined rows holds two layers' keys and values in fp32 and one in fp16
     over the padded width, `5 * (2 * kv_heads * head_dim * 2)` bytes per token of `w` (measured: 20.5 KB on this model, for one, two and three rows from 4K to 258K tokens; charged today: next to nothing);
   - until its first token only: its prompt chunk's workspace, its embeddings (two copies in the dtype they are computed in; measured 1.5), its media towers. After that this part is given back.
   A join that widens the group raises the peers' share too. The new price applies only where the floor is the whole context; otherwise, and for a group wider than the floor, stage 2's price stays.
5. An error in the middle of a join or a leave ends the requests of that batch and drops its engine at once: nothing filters or evaluates the half-changed batch again. Every client gets its error, the charges and references are released, the pool's idle chats are
   untouched, and the next request is served. A join with a side that holds rows but no storage is refused before anything changes (today it gives a wrong cache; no caller does it).
6. Not changed: chats that the serial or session route serves, the fp16 layout and its charge, and pausing a request (it takes a copy of its row first; its present charge stays).

How this is built is the implementer's choice. A prototype without a model that evaluates and frees layer by layer gave bit-equal rows and peaks of N plus 0.15 to 0.25 caches; it cleared the incoming list by hand and had no pending work, so it proves the direction only.

**Acceptance A**
- A1. Hermetic, on the real engine classes and arrays: joins and leaves in every order (shorter joins longer, longer joins shorter, first / middle / last leaves, a batch without rows, a padded survivor left alone, a nearly full row joins, leaves and another joins), every TurboQuant
  state type, with and without a floor. In **each** ordering: contents as in 3, peak as in 1, capacity as in 2, and the charge at least the peak in every window. Today's code is the known positive that breaks the peak and the capacity. An injected failure at each layer of a join and of a leave, through the server's own error path.
- A2. On the weights of `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, the engine in-process, one schedule fixed by step counts (three rows, two joins, three leaves, 2K to 32K tokens), base against repair: token ids equal; peak above the larger group at most one layer's rows of that
  group plus one row of it plus 64 MiB; in every window, change and step apart, the charge in force covers the raw peak, workspace included. A missing window or charge fails. The base run has to break the bound, else the run proves nothing.
- A3. Served, 45 GB limit, no idle chat held, prompts, lengths and arrival fixed beforehand: three requests on `/v1/completions` are decoded in one batch at the same time (three rows in the engine, not three open streams), and no window crosses the limit. On the base the third waits. Then once with three requests of about 100K tokens of width each. Answers equal the base's where both decode the same group.
- A4. With APC off, single requests are answered as before on all six served models (`bench.r1_identity`), and one request alone on `/v1/completions` too. Joined rows are A1 to A3's.

## Part B: speed under the pool's allocator limit (R6), before the library is frozen

- `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, shipped cache against APC: cold prefill of 16K and 240K, decode after each (a fixed number of tokens), and a warm turn (2K new tokens on 100K of history). Same inputs, seeds and lengths in both arms.
- **What is timed:** at the client, from sending the request to the first generated token, and from there to the last; the server's rates are recorded beside it. Each row also records the tokens reused and read, the allocator limit in force, the kernel and predictor routes, and power, GPU and memory state during the run.
- At least five runs per cell and arm in alternating blocks, at least 10 minutes idle between arms, 140 W, idle GPU at most 5 % (L82).
- **Rule:** APC is at most 5 % slower in every cell (median of the paired ratios, with its interval). An interval that includes 5 % gets five more runs; if it still does, the numbers go to the operator. A slower cell is first repeated with the allocator limit equal in both arms, which shows whether R6 is
  the cause; then raising the reserve is allowed (a constant; what it costs in usable memory is stated). If no reserve helps, the operator decides.
- The library is frozen after this. A later change to it repeats what it can affect.

## Part C: memory, switching and defaults

1. **Switch cost, two hot slots against one, 45 GB:** one frozen request schedule for both, chats of 32K, 128K and 255K. A row counts only if it took the intended way (hot or parked) from the intended boundary. Recorded apart: compacting another chat, expanding this one,
   anything dropped, first generated token; and the memory of each. The allocator state at the start of each cell is recorded, with a pause between cells.
2. **Capacity:** stage 2's roster (four 255K chats, 45 GB) once more on the frozen library, at the setting that 1 favours. Stage 2 ran both settings; they differed by 0.12 GB.
3. **A larger limit** for this 128 GB box is projected from the measured sizes and labelled so. The 45 GB runs are a memory budget on this box, not a 64 GB machine: real memory pressure there stays untested, and the README says so (C506).
4. **Subagents:** a parent chat of about 100K tokens and three subagents that share one system prompt and tools (about 12K), each growing from 16K to 40K over eight turns, sent at the same time; the answers in the history are fixed, so both arms do the same work. The daily shipped setting (two sessions) against APC at 45 GB.
   Reported: total time, tokens read again, the tokens each subagent took from the shared prefix, waiting time to the first token per request. Descriptive; no pass rule.
5. **Defaults:** from 1 to 4, before part D, the designer proposes `apc_max_hot` and `apc_memory_limit_gb`, and fills the README table (one user with two chats, one user with many, subagents, several users). Part D runs at the proposed setting; the operator rules on it at the end. Another ruling repeats 2 and D3.

## Part D: certification

**What APC can change.** The model, its tune, the KV mode, the kernels and the predictor are the certified ones. APC only decides from which stored state a request starts. So:

1. **Cold requests (carry-over by identity), axis by axis.** The identity fixtures of the first pick (reasoning, code, judging, long context, tools, pictures; drawn from the certified corpora), served with an empty pool under APC and on the shipped cache. An axis carries over when, for its fixtures: every answer is equal;
   the worker shows that APC served the request and did not pass it by; and the prompt was read in the same pieces (the cuts of the prefill), with the same seed, kernels and predictor. The fixtures of an axis must reach its certified lengths; where they do not (long context, 128K), one is added. All certified runs set their seed; a request without one draws a
   random one on APC, which is stated and not a difference in quality. An axis that misses one of these does not carry over: it is explained, or run again under its own rule.
2. **Warm requests (stage 2's instrument on the frozen library).** Parts P and S on **all five** served chat models: no request reuses less, comparable answers equal, every restored state bit-equal to what the writing run held.
   - The verdict counts apart: compared warm, compared cold only, listed with another start or cut. A listed answer must still pass its own check where it has one (the planted fact, the picture's colour, the tool called with its arguments).
   - What applies to a model is written down before its run. `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` reads text only: its media cases and the swapped-picture control do not apply; the control is shown on the vision models.
   - A model without PASS on both parts (FAIL or VOID) is not switched in stage 4; the others are. The task model stays without APC (short single requests; the setting needs a vision-type entry).
3. **Agentic work (first pick only).** tg1, shipped cache against APC at the proposed setting, the same tasks and paired seeds in both arms, two independently loaded sessions with different schedules, and a same-seed reload control. Rule as before (C173, per session, clustered by item): point estimate at least -5 pp and loss bound at most 10 pp.
   Beside it, per session: messages whose whole visible input is equal are compared byte by byte, with their share of all messages; and the two-judge panel. Neither replaces the verdict.
   Expected: such messages are identical, since both routes cut the prompt at the same places and store a finished turn the same way. A difference there is explained before a verdict is given. If tg1 is undecided, the agentic certification stays open and the operator decides about tg2 (about 21 more GPU hours).
4. **A prefix written by the predictor's verify path (L14).** In stage 2's records none of the 100 restores (both models, one and two hot slots, thinking on and off, tools, media, cancel) reused such a row: every one was written by prefill or by the replay of the answer. The witness keeps counting in 2, for all five models and up to 70K tokens.
   If one appears, those requests are measured on their own before certification.
5. **Record.** The registry comment of the first pick gains `CERTIFIED M87 stage 3 <date>` for APC with the evidence; the keys themselves stay out of the shipped configuration until stage 4.

## Instruments (built or changed for this stage; tests first)

- `bench.r1_identity`: a candidate arm may differ in APC alone (the two registry keys and the APC environment), stated in the proof; the pool is emptied before every request.
- The tg1 runner: an APC arm, recorded in its identity; today its checks refuse an APC environment. Nothing else of it changes.
- `bench.m87_s2_served`: three more models, a text-only schedule, and the witness's "how written" in the committed verdict.
- Parts B, C 1 and C 4: one small driver on the existing capacity and arm helpers; it refuses a busy idle GPU and records the macOS version (L81, L82).

## Supported conditions and threat model

Stage 2's. New here: up to three requests decoded together outside the chat endpoint. The failures that matter: (T1) a joined row reads another row's or shifted state; (T2) the charge is below the real peak and the limit is crossed; (T3) a certification claimed for something that was not compared;
(T4) a speed loss hidden by the state of the box.

## Order and cost (GPU hours, from stage 2's own runs)

A (build, A1 to A3: about 2 h) → B (about 6 h) → library frozen → C (about 4.5 h) → the setting proposed → A4 (3.6 h) and D1 (0.4 h, its shipped arm is A4's record) → D2 (5 h) → D3 (about 12 h) → gates (fork 1.3 h, stack 2.3 h) → README, records → the operator.
About 37 GPU hours; about 58 if the operator asks for tg2. The bump lands once, at the end, with the operator's word.

## Not in this stage

- **Fast parallel decoding** (the fast kernels and the predictor for joined rows, chats joining a batch): its own item after stage 5, starting with a measurement of what it could gain. Until then chats stay one at a time.
- The residuals of L79: none is on a supported path that was shown to fail. Each stays listed there, with one duty: a model that is added is checked for position ids and masks that depend on more than tokens and media.
- The switch, several users, removing the legacy cache.

## Open questions, with the designer's answers

- **Q1. Is tg1 needed when identity holds?** Yes, once: it is the only run in which real agents drive APC for hours. Counterpoint: 12 GPU hours for a result that identity largely fixes in advance.
- **Q2. Repair the fp16 layout too (a third row is charged about 1.7 times what it takes)?** No: it only waits longer than needed, and the operator's ruling names the TurboQuant cost. Counterpoint: the same code would likely serve both.
- **Q3. Certify the other models in full?** No (C506): stage 2's comparison shows that APC answers as the shipped cache does. Counterpoint: their agentic use on APC is then inferred from the first pick's.

## Step-back (GPT-6.2 Sol High, from the request and the code, without this text)

It found nothing better than the order ruled in C506 with a narrow repair. Its one alternative relaxes the request: **requests outside the chat endpoint wait their turn too** (`--max-num-seqs 1`, an existing option), with the subagents on the chat route. It avoids the peak without a repair, and at 16K it would likely finish sooner;
it gives up joined decoding, and a later request waits longer for its first token. Designer: declined, since the operator wants the repair and no known client uses those endpoints; the subagents are on the chat route already. It stays available as a setting.

## Panel ledger, round 1 (GPT-6.2 Sol High, 10 findings; GLM 5.2 High, 7 and 1 scope request; raw in `$STACK_WORKDIR/m87s3/spec-r1/`)

| finding | disposition |
|---|---|
| evaluating a layer does not free it while others refer to it (S1) | adopted: A 1, measured on the engine through the next step |
| nearly full rows grow past the floor and keep it (S2) | adopted: A 2; reproduced by the designer |
| "empty side" has two meanings; a request alone also uses the batch engine (S3) | adopted: A 5, A1, A4 |
| a failed join is cleaned up through the damaged batch; pausing copies a row (S4) | adopted: A 5; pausing keeps its charge, A 6 |
| equal fixtures alone do not carry a certificate (S5) | adopted: D 1, axis by axis |
| listed and cold-only answers hide a wrong warm one; a text-only model cannot meet the media rules (S6) | adopted: D 2 |
| the kept rows' origin depends on more than thinking (S7) | adapted: the claim about the shipped route is dropped; stage 2's records answer it for APC, and the count goes on |
| causes of the joint slowness and of a slow cell are not shown (S8) | adopted: worded as read, not measured; part B's timing and control |
| the switch is not isolated, the shared prefix not proven (S9) | adopted: part C |
| the hours do not add up; seeds; defaults before tg1; tg2 not funded (S10, G F4) | adopted |
| all join and leave terms, checked in every ordering (G F1, F2, SR1) | adopted: A 4, A1 |
| idle between switch cells (G F3) | adapted: a pause and the recorded allocator state; "cold" is not claimed to be the 64 GB case |
| A4 reads as if it covered joined rows (G F5) | adopted |
| VOID is not a pass (G F6) | adopted: D 2 |
| three runs are too few for a 5 % rule (G F7) | adapted: five, then ten, with the interval |

## Panel ledger, round 2 (verify of part A's candidate 2; Sol 6 points, GLM 4 minor and 1 note; raw in `$STACK_WORKDIR/m87s3/rev-a/`)

| finding | disposition |
|---|---|
| the price is not tied to the engine's own floor; the driver waits for the GPU before it measures, mixes two phases and lets missing data pass (S5) | adopted: A 4 (last sentence), A2 |
| a leave that fails while a request is paused bypasses the clean-up of the batch (S4) | adopted: A 5 holds for pausing too |
| the unquantized last layer can grow past the floor after a leave (S2) | adopted: A 1 and A 2 hold for every layer of this layout |
| without a floor the first step after a join grows every layer at once (S1) | declined: every served model has the floor at the context (standing rule); the new price does not apply there |
| two sides that both have rows and no storage; deeper nested layers (S3) | declined: nothing is lost or misread when neither side has storage; no served layout nests deeper |
| DFlash batches are not repaired (S6) | declined: none is served; they keep stage 2's price |
| a group wider than the floor keeps the old price (G1) | declined: a group is as wide as its widest row, and a row is capped at the floor |
| the donor's cache is emptied (G2); pausing on this layout has no test (G3) | adapted: one test that pauses and resumes on this layout, and the donor's use documented |
