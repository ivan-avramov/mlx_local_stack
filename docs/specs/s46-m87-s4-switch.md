# M87 stage 4 — switch the stack to APC

Version 0.1 (2026-12-29 UTC, designer, session 46; before the panel). Four-eyes STRICT: a served-configuration change and the harness facts every later row rests on. Rulings: C428 / C429 / C435 (one tenant, shared prefixes), C509 / C511 (`apc_max_hot: 1`, `apc_memory_limit_gb: 42`), L96. Umbrella `docs/specs/m87-apc-retire-legacy.md`.
Base: stack `19d571e04`, `mlx-vlm` `edd858cf`, `mlx-serve` `370edb48`. **legacy** = the per-chat session cache that ships today.

## Goal

The operator's daily stack and every new benchmark run keep chats in APC instead of the legacy cache, with what stage 3 certified. Solving it means:

- **One place says which cache a model uses**, the daily driver and the benchmarks read the same place, and going back is one small change there.
- **Every new row records the cache it really ran on**, from the running worker, and a row on one cache is never pooled with a row on the other.
- **A benchmark item starts from nothing**, as it does today; APC would otherwise keep earlier items for hours.
- Old rows, certifications and the instruments of finished campaigns stay valid and readable.

## The switch: the registry entry

A model whose entry in `main_models.yaml` carries `apc_max_hot` and `apc_memory_limit_gb` is served on APC; an entry without them is served on legacy.

Today the two keys become worker flags, and the flags do nothing unless four environment variables reach the worker through the router's environment (`APC_ENABLED=1`, `MLX_VLM_SERIAL_TEXT_APC=1`, `APC_DISK_ENABLED=0`, `APC_DEFAULT_TENANT=<any>`). So today every launcher (`runserver.sh`, the lean start in AGENTS and every harness launcher) would have to carry them, and one that forgets serves legacy with APC flags in its command line.

**Change in `mlx-serve`:** when it starts a worker for an entry with the keys, it gives that worker the four variables; a variable already set in the router's environment wins (the instruments of stages 1 to 3 set them, and must keep working). For an entry without the keys nothing changes. An entry with only one of the two keys is refused when the registry is loaded. `mlx-vlm` does not change.

Why the registry and not the launchers: the harness already verifies the registry of the running router by path and hash (M50, C106), so the cache is covered by a check that exists; each model is switched, or switched back, alone; nothing has to be remembered at a start.
Counterpoint: it touches a second fork and so costs three gates instead of one (about 1.5 h more).

**Which models.** All five served chat models: `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` (certified in full), `Qwen3.8-27B-mlx-uniform-4bit`, `Ornith-1.0-35B-mlx-uniform-4bit`, `Qwen3.6-27B-Opus-Distill-OptiQ-4bit`, `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` (continued chats as on legacy; L93's supplements included). The task model `mlx-community/Qwen2.5-1.5B-Instruct-4bit` stays on legacy (short single requests; it is started by `runserver.sh`, not by `mlx-serve`).
Each entry's keys carry a comment: `CERTIFIED M87 stage 3 2026-12-29` on the first pick (this settles L96's deferred comment), `PASS M87 stage 3 part D 2` on the others.

## The stack

- **`runserver.sh`:** it keeps removing inherited APC variables before it starts anything, so the task model stays as it is and the registry alone decides. `MLX_VLM_CACHE_SESSION_MAX=2` stays: it governs a model that is switched back. The comments say what is true now.
- **OpenWebUI and opencode:** no change. All clients of the box are one tenant; chats share common prefixes (C435).
- **What the operator will notice:** a parked chat returns in seconds instead of minutes; the worker keeps chats up to the limit while idle, so after a few long chats it sits near 40 GB until the model is unloaded. The README says so.

## The harness

| Part | Needed outcome |
|---|---|
| `provenance.apc_state` | says APC when the served entry has the keys or the router's environment enables it; `unknown` when neither can be read. Never from the operator's declaration against the facts |
| `arm_identity`, `chain_ops.cache_fact_problems` | the running worker's environment and flags must match what the served entry declares, whichever cache it is; a mismatch refuses. The router's own environment is no longer required to say APC |
| tg1 chain | the cache follows the registry; `--cache` stays only to insist on one (a mismatch refuses). One item per invocation with the pool emptied before it, as in stage 3 |
| tg2 and single probe runs (`run_opencode_probe_v2.py`, `run_tg1_probe.py`, `run_tg2_probe.py`) | the pool is emptied before each item; within an item the agent's chat stays warm |
| `client` / `generate` (all single-prompt suites) | the pool is emptied before each item; the row records that it was |
| Launchers and live checks that refuse APC variables in a worker (`r1_identity`, `m86_w4_served`, `s34_carry_over`) | `r1_identity` serves the upstream syncs and must accept an arm on either cache, as its registry declares. The other two belong to finished campaigns: they stay as they are and refuse an APC registry with a clear message |
| `compare`, `compare_predictor`, resume | unchanged rules: never resume or pool across caches; speed and memory never compared across them; accuracy may be, and the output names the difference |
| `test_provenance_fingerprint` | the guard "runserver does not enable APC" becomes "no launcher sets an APC variable, and every served chat entry carries both keys" |

An emptied pool must be confirmed by the worker's answer (`status: cleared`); anything else aborts the run and grades nothing (transport rule). On a legacy arm nothing is sent.

## What stays valid, what is measured again

- **Accuracy rows and certifications carry over.** Stage 3 found cold answers identical on every axis (26 of 26), all 449 comparable agent messages identical over 43 tasks and two sessions, and continued chats equal on all five models. The tables label the cache of each row; old rows say legacy.
- **Speed and memory** are never compared across caches. The first pick has both (stage 3, parts B and C). The other four have their APC peak at one 255K chat; their speed on APC is measured when a decision first needs it, not before.
- **High Power mode** is part of a speed baseline from now on (L95): the lean start checks `powermode` and the row records it (this takes the open half of L81 / L95 with it, because every speed baseline is new anyway).

## Acceptance (on the committed candidate, unmodified, before the operator's word)

1. **Daily stack:** `runserver.sh` from the candidate. Each of the five models in turn: its worker shows the four variables, both flags and APC in `/health`; a chat, another chat, the first again: it reuses its history. The task model shows none of it. A model swap leaves no chat of the old model.
2. **One hour of mixed use:** OpenWebUI chats (text, one picture, titles, one regenerated and one edited answer, one stopped answer), an opencode session with a subagent, two model swaps. No error, no refused request, the stack's sum under 48 GB as sampled in L96.
3. **Benchmarks:** a lean router: five items of one single-prompt suite, one tg1 item, one tg2 item. Every row says APC, confirmed by the worker; every item starts cold; the grades are those of the same items on legacy, or the difference is explained.
4. **Known negatives:** a registry with one key; a worker whose environment disagrees with its entry; a pool reset that is declined; a resume of a legacy file on APC. Each refuses.
5. **The way back:** the first pick's two lines removed, the router restarted: legacy again, rows say legacy, and three fixed prompts answer as before.
6. The upstream-sync instrument runs one model with both arms on APC and reports identical.

## Supported conditions and threat model

One operator, one box, one model at a time, one tenant, the registry as committed. The failures that matter: (T1) rows labelled with a cache they did not run on; (T2) an item that starts from another item's state; (T3) a worker on legacy although its entry says APC, or the reverse, unnoticed; (T4) the daily stack using more memory than C511 allows; (T5) no quick way back.
Not defended: an operator who sets contradicting variables by hand (the worker's facts then refuse the benchmark, which is enough).

## Order and cost

1. `mlx-serve` change, tests first; its gate; push (operator's word).
2. Harness, `runserver.sh`, registry and documents on one branch, never on local `main` before the word (a registry change is a daily-driver change).
3. Acceptance runs: about 3 GPU hours, one of them the mixed hour.
4. Gates on the exact commits: `mlx-vlm` paired with the new `mlx-serve` (1.2 h), stack (2.2 h).
5. The operator's word: the stack bump on `main` and its push. The daily stack is on APC from the next start.

AGENTS changes with the switch: the runtime rule (benchmark routers, `APC_ENABLED`), the lean start, the cache key in "Benchmark validity". `docs/serving-path.md`: the section "APC is OFF" is replaced, its history kept.

## Not in this stage

Several users and their isolation (stage 5); removing legacy (stage 6: `cache_session_shrink`, `MLX_VLM_CACHE_SESSION_MAX` and the session code go there); fast parallel decoding (L85); APC's disk tier; new accuracy campaigns.

## Open questions, with the designer's answers

- **Q1. Switch all five models, or the first pick alone?** All five: each passed what stage 3 asked, and two caches in daily use is the harder state to reason about. Counterpoint: only the first pick had hours of real agent work on APC.
- **Q2. Benchmarks on APC as well?** Yes: the project measures what it serves. Counterpoint: old speed rows lose their direct partner.
- **Q3. Empty the pool before each item, or allow warm starts?** Empty it: today's items start cold, and order effects are the hardest errors to find later. Counterpoint: a shared system prompt is read again for each item (seconds each).
