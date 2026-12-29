# M87 stage 4 — switch the stack to APC

Version 0.3 (2026-12-29 UTC, designer, session 46; panel rounds 1 and 2 applied, ledgers at the end; ready for the operator). Four-eyes STRICT: a served-configuration change and the harness facts every later row rests on. Rulings: C428 / C429 / C435 (one tenant, shared prefixes), C509 / C511 (`apc_max_hot: 1`, `apc_memory_limit_gb: 42`), L96. Umbrella `docs/specs/m87-apc-retire-legacy.md`.
Base: stack `19d571e04`, `mlx-vlm` `edd858cf`, `mlx-serve` `370edb48`. **legacy** = the per-chat session cache that ships today.

## Goal

The operator's daily stack and new benchmark runs keep chats in APC instead of the legacy cache, with the settings stage 3 certified. Solving it means:

- **One place says which cache a model uses**; the daily driver and the benchmarks read the same place, and going back is one line there.
- **Every new row records the cache it really ran on**, taken from the running worker; the registry is only the expectation it is checked against. Rows on different caches are never pooled.
- **On APC a benchmark item starts from nothing.** APC would otherwise keep earlier items for hours.
- Old rows, certifications and the instruments of finished campaigns stay valid and readable.

## The switch: one line in the registry entry

    chat_cache: apc            # or: legacy
    apc_max_hot: 1
    apc_memory_limit_gb: 42

Today the two APC settings become worker flags, and the flags do nothing unless four environment variables reach the worker through the router's environment (`APC_ENABLED=1`, `MLX_VLM_SERIAL_TEXT_APC=1`, `APC_DISK_ENABLED=0`, `APC_DEFAULT_TENANT=<any>`). Every launcher would have to carry them, and one that forgets serves legacy with APC flags on its command line.

**Change in `mlx-serve`**, by the entry's `chat_cache`:

| value | the worker it starts |
|---|---|
| `apc` | gets both flags and exactly the four variables; every other APC variable of the router's environment is kept from it (an old `APC_CHECKPOINT_ENTRIES` in `.env` would otherwise stop the worker). Both settings are required and the type must be `vision`, else the registry is refused |
| `legacy` | gets no APC flag and no APC variable, whatever the two settings say, so the way back is this one word |
| absent | exactly as today: flags and environment pass through. The pinned arms of stages 1 to 3 (one of which sets only one key) keep working |

`mlx-vlm` does not change.

Why the registry and not the launchers: the harness already checks the running router's registry by path and hash (M50, C106); each model is switched, or switched back, alone; nothing has to be remembered at a start.
Counterpoint: it touches a second fork and so costs three gates instead of one (about 1.5 h more).

**Which models.** All five served chat models get `apc`. What each comment may claim:

- `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`: `CERTIFIED M87 stage 3 2026-12-29` (settles L96's deferred comment).
- `Qwen3.8-27B-mlx-uniform-4bit`, `Ornith-1.0-35B-mlx-uniform-4bit`, `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit`: `PROVISIONAL on APC: continued chats PASS (M87 stage 3 part D 2)`. No agentic run on APC. For the last one, the supplement of L93 compares APC warm with APC cold, not with legacy.

The task model `mlx-community/Qwen2.5-1.5B-Instruct-4bit` stays on legacy: short single requests, started by `runserver.sh` and not by `mlx-serve`.

## The stack

- **`runserver.sh`** keeps removing the two inherited enable variables, so the task model stays as it is. `MLX_VLM_CACHE_SESSION_MAX=2` stays: it governs a model that is switched back. The comments say what is true now.
- **OpenWebUI and opencode:** no change. All clients of the box are one tenant; chats share common prefixes (C435).
- **What the operator will notice** (README): a chat that is still held returns in seconds; one that was dropped for room is read again in full, which takes minutes at 255K. About three chats of 255K are held. The worker keeps chats up to the limit while idle, so after a few long chats it sits near 40 GB until the model is unloaded.

## The harness

**The fact.** One helper answers "which cache does the loaded worker of this model run?" from the worker itself: its process belongs to the verified router and serves this model; its environment and flags; and, for APC, the chat pool in `/metrics` with its two limits. `/health` alone proves only that a cache manager exists. If the fact differs from the entry's `chat_cache`, or cannot be read, the run refuses before its first item. An entry without `chat_cache` expects what the environment and flags say.
An APC worker can still serve a single request uncached (`route=bypass`). Each APC item therefore records, for each of its own requests by request id, the route and the reused tokens; a line that belongs to no request of the item counts for nothing. A bypass, or a request without its line, is shown on the row, keeps the row out of speed and memory baselines, and is a failure in the acceptance runs.
A lean router has no worker before the first request. So the registry's expectation decides paths and resume checks, which change nothing; after each load the fact is read, and only then are the manifest and that load's rows written. A failed reading leaves existing files untouched.

**The empty start.** One helper empties the pool at the start of an item: the worker is idle, the reset is sent, the worker confirms it. Anything else aborts the run and grades nothing (transport rule). It belongs to the logical item, never to an HTTP request: the turns of an agent stay warm. Whatever runs the item owns it (the probe, also under a chain, which then no longer resets on its own): exactly one confirmed reset per attempt, recorded with the item.
**Every entry point that sends requests to the router is either wired this way or refuses an APC model** and says so; none runs unwired. The build starts with that inventory; `run_reasoning`, `run_retrieval` and `retrieval` are on it besides the table's.
 On legacy nothing is sent and nothing changes (legacy items are mostly, not always, cold: repeated samples of one LiveCodeBench item share a prefix today; those rows stay as they are).

| Part | Needed outcome |
|---|---|
| `provenance` (`apc_state`, runtime block) | records the fact for the model at hand. `MLX_BENCH_APC` can no longer override an observed fact; its test and its sentence in `serving-path.md` follow |
| single-prompt suites (`generate`), AgentBench, both BFCL runners | the fact and the empty start, per item. AgentBench calls the same client once per turn: reset per task only. The native BFCL runner sends several items at once: on APC it runs them one by one. Both BFCL runners write to one place per model and overwrite: results, scores and summary of another cache are refused before anything is generated |
| `run_opencode_probe_v2.py`, `run_tg1_probe.py`, `run_tg2_probe.py` | the same, per item |
| tg1 chain (`run_tg1_chain.py`, `chain_core`, `chain_ops`: served-entry, environment, identity and cache-fact checks) | the cache follows the registry, and `--cache` only insists on one. The router needs no APC variable any more. A leg whose models are on different caches refuses and says to run them apart. The reader of stage 3's tg1 records (`m87_s3_tg1.py`) shares these checks and must still accept those records |
| tg2 chain (`run_tg2_chain.py`) and the other P426 / M76 entry points, `s34_carry_over`, `m86_w4_served` | belong to finished campaigns on pinned legacy arms: unchanged, and they refuse an APC entry with a message that says so. A tg2 chain on APC is its own item, due before the next tg2 leg |
| `r1_identity` (the upstream syncs) | each arm follows its own registry: on APC the pool is emptied before each fixture and the route is recorded, on both arms; the check "a cold request reports 0 cached tokens" then holds on APC too. The one-sided `--apc-candidate` proof keeps its meaning |
| resume (`generate`'s stale check) | today a file made under another configuration gets a warning and the run goes on. **Across caches it refuses before anything is read or written,** and the message says how to start a separate file. A manifest whose format is older than the cache record counts as legacy; one that should record the cache and does not, or says `unknown`, refuses. `--clean-stale` never deletes a file because of its cache |
| `compare`, `compare_predictor`, `agentbench_compare` | pooling refuses rows on different caches, on every metric, also when each benchmark in the pool matches within itself. Speed and memory refuse them too, and refuse two unknown caches. A paired accuracy comparison across caches at the same serving code is allowed and names both. Across the bump itself the existing refusal on changed serving code stays: carry-over is argued in the records (as in C484), not computed |
| power mode | recorded with every speed or memory capture (`powermode`); a speed comparison between new rows needs both modes known and equal (L95); older rows keep their documented mode |
| `test_provenance_fingerprint` | "runserver does not enable APC" becomes "no current launcher sets an APC variable, and every served chat entry says `chat_cache: apc` with both settings" |

## What stays valid, what is measured again

- **Old rows are evidence for what they ran on:** legacy. The first pick's certifications carry over to APC on stage 3's evidence: 26 of 26 cold answers identical (`identity-on/`, at a limit of 45), tg1 at 42 with 43 of 43 in both sessions and all 449 comparable agent messages identical, 25 of them from the reload control (`tg1/`), and the continued chats (`continued/`, at 45). For the other four the transfer is provisional, on their continued chats.
- **Speed and memory** are never compared across caches. The first pick has both on APC, in Automatic power mode; the other four have their peak at one 255K chat. More is measured when a decision needs it.

## Acceptance (on the committed candidate, unmodified, before the operator's word)

1. **Daily stack:** `runserver.sh` from the candidate; each of the five models in turn: the fact says APC with both limits; a chat, another chat, the first again reuses its history, shown by the route of that request. The task model is on legacy. After a model swap the pool is empty.
2. **The stress load of L96 again** (`benchmark/results/m87/s3/whole-stack/`: a parent of 110K tokens and three subagents beside OpenWebUI chats), on the first pick, plus chats of 255K until one is dropped: the stack's sum stays under 48 GB; a named chat that was parked, not the current one, returns with `route=apc` and its history restored; the dropped one is the oldest and is read again; no error.
3. **Mixed use, one hour:** OpenWebUI (text, a picture, titles, a regenerated, an edited and a stopped answer), an opencode session with a subagent, two model swaps. No error, no refused request, no bypass.
4. **Benchmarks:** a lean router; five items of one single-prompt suite, one AgentBench task, three native BFCL items, one BFCL item by the adapter runner, two tg1 items by the chain and two in one probe run, one tg2 item by the probe. Each item shows exactly one confirmed reset. A pool warmed with the same prefix beforehand must not show in the item's first request. Grades equal those of the same items on legacy, or the difference is explained.
5. **Known negatives, each refuses:** `apc` without one of its settings; a worker whose facts differ from its entry; a declined reset; a resume of a legacy file (half done and complete), of a file whose cache is unknown, and each with `--clean-stale`; a BFCL run over legacy results; a chain over models on different caches; the tg2 chain; an entry point that is not wired; pooled rows across caches. A stage 3 tg1 record still reads as valid.
6. **The way back:** the first pick on `legacy`, router restarted: the fact and the rows say legacy, and three fixed prompts answer as before the switch.
7. **Upstream sync:** `r1_identity` on one model with both arms on APC: every fixture cold, routes recorded, identical.

## Supported conditions and threat model

One operator, one box, one model at a time, one tenant, the registry as committed. The failures that matter: (T1) rows labelled with a cache they did not run on; (T2) an item that starts from another item's state; (T3) a worker on another cache than its entry says, unnoticed; (T4) the daily stack using more memory than C511 allows; (T5) no quick way back.
Not defended: variables set by hand for a daily session (the worker's facts refuse the benchmarks, which is enough). This box has 128 GB: memory pressure on a 64 GB machine stays untested (C506).

## Order and cost

1. `mlx-serve` change, tests first; its gate; push (operator's word).
2. Harness, `runserver.sh`, registry and documents on one branch, never on local `main` before the word (a registry change is a daily-driver change).
3. Acceptance runs: about 4 to 5 GPU hours.
4. Gates on the exact commits: `mlx-vlm` paired with the new `mlx-serve` (1.2 h), stack (2.2 h).
5. The operator's word: the stack bump on `main` and its push. The daily stack is on APC from its next start.

AGENTS changes with the switch: the runtime rule (benchmark routers, `APC_ENABLED`), the registry rule, the empty start under "Benchmark validity". `docs/serving-path.md`: "APC is OFF" is replaced, its history kept.

## Not in this stage

Several users and their isolation (stage 5); removing legacy (stage 6: `cache_session_shrink`, `MLX_VLM_CACHE_SESSION_MAX`, the session code, the value `legacy`); fast parallel decoding (L85); APC's disk tier; a tg2 chain on APC; new accuracy campaigns.

## Open questions, with the designer's answers

- **Q1. Switch all five models, or the first pick alone?** All five: each passed what stage 3 asked, and two caches in daily use is the harder state to reason about. Counterpoint: only the first pick had hours of real agent work on APC.
- **Q2. Benchmarks on APC as well?** Yes: the project measures what it serves. Counterpoint: old speed rows lose their direct partner.
- **Q3. Empty the pool before each item, or allow warm starts?** Empty it: order effects are the hardest errors to find later. Counterpoint: a shared system prompt is read again for each item (seconds each).
- **Q4. Bring the tg2 chain to APC now?** No: it is bound to the receipts of a finished campaign, and no tg2 leg is planned. Counterpoint: the next tg2 leg starts with that work, and until then tg2 legs run on legacy arms alone. The operator's go for this specification includes that exclusion.

## Panel ledger, round 1 (GPT-6.2 Sol High, 12 findings; GLM 5.2 High, 6 and 1 scope request; raw in `$STACK_WORKDIR/m87s4/spec-r1/`)

| Finding | Raised by | Disposition |
|---|---|---|
| The registry and `/health` were taken for the fact | Sol 1, GLM 4 and scope request | adopted: the worker's own facts, and the route per request |
| A resume warns and then mixes caches | Sol 2 | adopted as a refusal; a separate output folder for APC declined (the refusal is enough) |
| A chain over models on different caches | Sol 3 | adapted: it refuses; per-model caches inside one chain would serve only a half rolled-back registry |
| The tg2 chain is bound to P426 | Sol 4 | adopted: stays on legacy arms, its APC form is a named later item (Q4) |
| The reset belongs to the item, not to the request; AgentBench, BFCL | Sol 5 | adopted |
| "Items start cold today" is not always true | Sol 6 | wording corrected; giving legacy items their own session ids declined: it would change legacy rows for a cache on its way out |
| The settings cannot double as the switch; leftover variables | Sol 7, GLM 2 | adopted: `chat_cache`, a clean APC environment for the worker |
| `r1_identity` needs reset and route on both arms | Sol 8, GLM 3 | adopted |
| `compare`: pooling not guarded; the bump itself refuses accuracy pairs | Sol 9 | adopted; no new cross-code comparison is built |
| Carry-over claimed for all five models | Sol 10 | adopted: the other four provisional |
| The mixed hour does not reach the limits | Sol 11 | adopted: L96's load and an eviction |
| Power mode recorded, not compared | Sol 12 | adopted |
| Chain environment checks, `MLX_BENCH_APC`, the model argument | GLM 1, 5, 6 | adopted |

## Panel ledger, round 2 (verification of v0.2; raw in `$STACK_WORKDIR/m87s4/spec-r2/`)

GLM 5.2 High: every finding resolved, nothing of substance; one note (test the tg2 chain's refusal), adopted. GPT-6.2 Sol High: seven of round 1's points resolved, the others sharpened, six new.

| Point (GPT-6.2 Sol High) | Disposition |
|---|---|
| Routes matched to request ids; the fact read after the load, before anything is written; one owner of the reset | adopted |
| Old files without a recorded cache: which are legacy | adopted: by the manifest's format |
| A tg1 chain over models on different caches should run | declined again: it exists only while one model is rolled back, and running them apart costs one more command |
| The tg2 chain on APC | the exclusion is put to the operator (Q4) |
| Evidence of the first pick stated with its limits; a parked chat named; power mode known on both sides | adopted |
| Standalone runners, BFCL's overwriting, `agentbench_compare`, the reader of stage 3's records | adopted: these consumers were missing |
| "The standing rules are in `project-rules.md`" | declined: that is `AGENTS.md`, renamed in the reviewers' copy |
