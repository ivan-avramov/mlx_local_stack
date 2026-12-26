# M87 stage 2 served instrument: implementer's report (Parts P and C, spec s45 v0.1)

## Files

| file | lines | what |
|---|---|---|
| `benchmark/bench/m87_s2_served.py` | 1,372 | the instrument: `freeze`, `run`, `compare`, `freeze-capacity`, `capacity` |
| `benchmark/bench/tests/test_m87_s2_served.py` | 671 | 30 hermetic tests: fake renderer, fake server (all four arms and the capacity pool) |
| `benchmark/bench/stack_gate_lanes.json` | +4 / −3 | `refresh-shared --by implementer`: the new bench module is a shared lane input (see Lanes) |

The module and tests come to 2,043 lines (the limit is 2,200). The tests take 2 to 3 s (the limit is 60 s). Nothing is committed.

Reused by import, unchanged:
- `m86_w4_served`: `Live` (through stage 1's `M87Live`: `cache_reset`, `chat_cancel`, `worker_metrics`, `log_*`), `write_new`, `load_json_sha`, `SAMPLING_KEYS`.
- `m87_s1_served`: `parse_routes`, `parse_memory`, `apc_block_of`, `summary_of`, `window_bound`, `window_set_problems`, `templated_ids`, `served_template_kwargs`, `lcp`, `InstrumentFault`, `REQUEST_TIMEOUT_S`, and the capacity builders `capacity_doc_problems`, `cap_size_prompt`, `cap_chat_ids`, `media_hits`, `corpus_root`, `_cap_tok`, `ECHO`, `T3_USER`.
- `s34_carry_over`: `send` (via `Live`), `post_raw`, `arm_pins`, `apc_vars`, `Watch`, `power_state`, scrub / portable / canon / sha helpers, `cap_messages`, `cap_turn2`, `body`, `corpus_text`, `load_tokenizer`, `tokenizer_facts`.
- `paths`, `rowschema.sample_seed`.

Written small instead of bent:
- `env_problems` / `worker_problems`: W4's and stage 1's hard-code `MLX_VLM_CACHE_SESSION_MAX=1` and one arm set.
- `registry_model` / `deployed_sampling`: `s34.registry_entry` and `W.deployed_sampling` hard-code V.
- `worker_log`: stage 1's hard-codes V's log name.

`Live.launch` writes `MLX_VLM_CACHE_SESSION_MAX=1` and then `extra_env`, so the arm's value comes last on the launch line and wins. The router and worker environments are checked against the arm after launch.

## The case table and its expected starts

The cases run in send order. Each case starts on a fresh cache: `POST /v1/cache/reset` on every arm, and on `apc-cold` before every request.

The "Expected start" column lists candidate boundaries in order. `freeze` resolves the **largest usable** one into a position with the model's tokenizer: it renders the message prefix and closes it with a sentinel message, so the rendering ends at the message boundary. The window is [position − 8, position].
- A boundary with media or a carried reply before it is written as `served prompt_tokens − k`: the worker's own count.
- A boundary with such content on both sides is refused at freeze.
- A cold first turn may share at most 64 tokens with an earlier request of its case, otherwise freeze refuses.

The positions per model land in `<schedule>.table.md` when the designer freezes. The kinds below are what the tests pin on the fake renderer.

| request | kind | chat id | carried | Expected start (candidates → resolved on the fake) |
|---|---|---|---|---|
| alt/A/t1, alt/B/t1 | alt | per chat | – | cold (0) |
| alt/A/t2, alt/B/t2 | alt | per chat | served reply | kept_end t1 (`served − k`) |
| alt/A/t3 | alt | per chat | served | kept_end A/t2, kept_end A/t1 |
| tool/T/t1 | tool | yes | – | cold |
| tool/T/t2 | tool | yes | served call + tool result | kept_end T/t1 |
| tool/T/t3 | tool | yes | served | kept_end T/t2 |
| edit/X/t1, t2 | edit | yes | fixed text | cold; kept_end t1 |
| edit/X/t3 (user turn 2 edited) | edit | yes | fixed | before user 2 of t2, kept_end t1 (the same point) |
| regen/X/t1, t2 | regen | yes | fixed | cold; kept_end t1 |
| regen/X/t2r (same body as t2) | regen | yes | fixed | **prompt_end of t2** (its last token is read), kept_end t1 |
| branch/X/t1, t2 | branch | yes | fixed | cold; kept_end t1 |
| branch/X/t3 (branch) | branch | yes | fixed | before user 2 of t2, kept_end t1 |
| branch/X/t4 (return) | branch | yes | fixed | kept_end t2 (the old branch), before user 2 of t3 |
| missing_id/X/t1, t2 | missing_id | **none** | fixed | cold; kept_end t1 |
| swap/X/t1, t2 (a model swap before t2) | swap | yes | fixed | cold; **cold** (the worker is replaced) |
| shared_system/S/t1 | shared_system | S | fixed | cold |
| shared_system/U/t1 (same system prompt, about 4K words) | shared_system | U | – | before user 1 of S/t1 |
| shared_system/S/t2, U/t2 | shared_system | per chat | fixed | kept_end of their t1 |
| same_id/P/t1, Q/t1 | same_id | **one id** | – | cold, cold |
| same_id/P/t2, Q/t2 | same_id | one id | fixed | kept_end of their own t1 |
| image_think/I/t1..t3 (red square, thinking on) | image_think | yes | fixed | cold; kept_end t1 (`served − k`); kept_end t2. Check 6 applies to t2 and t3 |
| image_nothink/J/t1, t2 (blue circle, thinking off) | image_nothink | yes | fixed | cold; kept_end t1 |
| image_swap/K/t1 (green square) | image_swap | yes | – | cold |
| image_swap/K/t2 (yellow circle, equal size) | image_swap | yes | – | before user 1 of K/t1 (abs, before the picture). `old` must answer green |
| image_swap/K/t3 | image_swap | yes | fixed | kept_end K/t2 |
| video/V/t1, t2 (red square moving, 8 frames at 2 fps) | video | yes | fixed | cold; kept_end t1 |
| video/V/t3 (clip swapped: blue, equal size) | video | yes | – | before user 1 of V/t1 |
| cancel/C/t1 (stream cut after 8 chunks) | cancel | yes | – | not checked (no usage); listed |
| cancel/C/t2 | cancel | yes | fixed | prompt_end of C/t1 if it is a prefix, else **before user 1** (what the fake resolves) |
| crossing/L/t1 (≤ 59,392 tokens), t2 (≥ 67,584) | crossing | yes | fixed | cold; kept_end t1 (crosses 65,536) |

Media come from stdlib code, not from files: PNGs of 224 px, and uncompressed 24-bit DIB AVIs of 112 px. Every chat's first user turn holds a marker `REF-xxxxxx`, a hash of case and chat. Small chats are 2K to 6K tokens of seeded word filler; `freeze` sizes the crossing chat with the tokenizer.

## Checks and the seeded fault that each one catches

| check | how | seeded fault (test) → result |
|---|---|---|
| 1 reuse | apc `cached_tokens` ≥ legacy's on every request with equal sent bodies | legacy above apc on branch/X/t4 (`test_fault_lower_reuse`); also through the fake server, apc 0 on same_id/P/t2 (`…_from_the_server`) → FAIL |
| 2 start | apc `cached_tokens` inside the frozen window | both arms at 1 on alt/B/t2 (`test_fault_wrong_start`) → FAIL, no reuse FAIL |
| 3 equality | equal bodies, equal start, equal case history (rid, sent sha, cached, prompt of every earlier request on both arms): reasoning, content, tool-call names and arguments, finish, completion count must be equal; otherwise listed; every case kind needs a compared pair | changed content sha at an equal start, edit/X/t2 → FAIL; legacy video bodies differ → no compared pair → VOID `['video']` (`test_fault_missing_case_kind`) |
| 4 vs cold | apc against apc-cold: the first character that differs, listed. A wrong colour or shape, or a marker from another chat, in **content** → FAIL in every arm but `old` | "blue square" on image_think/I/t2 → FAIL; `old` naming the wrong colour → still PASS (exempt); alt/A's marker in apc-cold alt/B/t2 → FAIL |
| 5 known positive | `old` must name the old colour on image_swap/K/t2; a missing `old` (or `apc-cold`) record → VOID | old answers "yellow circle" → VOID; no `old` record → VOID |
| 6 image thinking | apc t2/t3 of image_think: uncached ≤ the last turn's new tokens + 8 | both arms cached 0 on I/t3 → FAIL |
| C window | every memory window's `window_bound` (stage 1's) ≤ limit; an unreadable set → VOID | prefill peak 50 GiB on B/t2 → FAIL |
| C completions | the `/v1/completions` request's windows ≤ limit; no report → VOID | 50 GiB on its prefill → FAIL |
| C reuse | every later turn ≥ 99 % of the chat's previous prompt (a dropped chat: ≤ 64) | covered by the PASS run and the record check below |
| C records | after each retire, the reported chat records = the chats that should be there (earlier set + this chat − named losses); extras only as written down | C/t3 report missing one record → FAIL "a chat lost without a reason" |
| C backings | `kv_backings` = number of records | D/t2 one backing too many → FAIL |
| C victim | each named loss = the least recently used live chat; D/t1 displacing nothing → VOID | loss names B at D/t1 → FAIL "…least recently used chat is A" |
| C transport | a transport error → `<out>.aborted.json` with gate FAIL, rc 3 | worker gone at C/t2 → rc 3 |

Also tested:
- Full PASS on four fake arms; `cmd_compare` exits 0.
- `freeze` twice → the same schedule, table and media bytes; it never overwrites.
- Media pixel and header checks.
- Expected-start resolution, and a refusal when media and a carried reply sit on both sides of the boundary.
- Wrong pins or registry keys → refused before launch (rc 2).
- A worker that is not the arm (`max_hot` 4) → abort rc 1 with `.aborted.json`.
- An arm worktree that changes during the run → abort at the exit re-check.
- A transport error → abort. Rerunning without `--resume` is refused; `--resume` with other arguments is refused; `--resume` reruns only the incomplete case (its partial row goes to `discarded`).
- A harness fault (worker log unreadable) reruns that one case.
- `compare` refuses an incomplete record.
- The capacity roster: D sized in [target − tolerance, target] from a window disjoint from A, B and C.

## Commands run and results

- `PYTHONPATH=benchmark ../../../mlx_local_stack/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --maxfail=10 benchmark/bench/tests/test_m87_s2_served.py`: **30 passed** in about 2 s on the last run.
  - Earlier iterations: 10 errors from a freeze refusal (a kept_end candidate on a non-prefix history, fixed), then 1 failure (the pool reader listed an unnamed loss, fixed).
- Regression set, run serially: `-n 4` is not available, `pytest-xdist` is missing in `.venv-bench` (`unrecognized arguments: -n`).
  - `… test_m86_w4*.py test_m87_s1*.py`: **280 passed, 10 errors**, stopped at the cap. Every error is `m87_s1_transient.PinObjectMissing: the fork pin c522fa28… is not in the object store of src/mlx-vlm`. That is a setup fault of this copy's submodule store, and stage 1's tests do not import the new module. I did not fetch into the submodule.
  - A second, diagnostic run without `test_m87_s1_impl.py`: **308 passed, 88 deselected, 10 errors**, all the same `PinObjectMissing`, in `test_m87_s1_impl_v023.py` and after. So the set ran fully once, plus two diagnostic reruns to classify the errors.
- `python -m bench.stack_lanes refresh-shared --by implementer --dry-run`: exactly 1 change (added `bench/m87_s2_served.py`). Then the real refresh wrote fingerprint `22336e7f95d6`. `test_c432_impl_lanes.py::test_the_committed_policy_is_ready…` failed before the refresh ("shared test inputs changed") and **passes** after it.
- Lint (`pyflakes`) needs approval in this sandbox, so it did not run. I checked the imports by hand.

## Lanes

- A new `bench/*.py` file is a shared lane input, so it made every approval stale until `refresh-shared`. I refreshed it once, as the last step after the module's final bytes; the policy diff is for the designer to review and commit.
- The test module is left **unclassified**, so it runs serially: the committed-policy test pins `len(approved) == 463`, and approving it would break that.
- If the module changes again, run `refresh-shared` again.

## What the specification left open, and what I chose

1. **APC switch on the launch line.** APC arms get stage 1's `APC_ENABLED=1 MLX_VLM_SERIAL_TEXT_APC=1 APC_DEFAULT_TENANT=m87s2 APC_DISK_ENABLED=0` and `MLX_VLM_CACHE_SESSION_MAX=1`. Legacy and `old` get `MLX_VLM_CACHE_SESSION_MAX=--session-max` (default 16, recorded) and no APC variable. Both are checked on the router, the worker, `/health` `apc_enabled` and `/metrics` `apc.serial` {`max_hot`, `memory_limit_bytes`}. If stage 2 switches APC differently, `APC_ENV` changes.
2. **Pins.** `legacy` defaults to `c522fa28`/`370edb4`. `old` defaults to `24232dcb` plus mlx-serve `370edb4`; the spec names only the mlx-vlm pin. APC arms must name `--vlm-pin`/`--serve-pin`. Each pin is checked as a prefix of the arm's gitlink; the registry must carry `apc_max_hot`/`apc_memory_limit_gb` equal to the arguments on APC arms, and neither on legacy/old.
3. **Clearing between cases.** `POST /v1/cache/reset` on the worker for every arm. I assume `c522fa28` and `24232dcb` serve it as stage 1's old pin did; if not, the run aborts (Transport).
4. **Expected start.**
   - The largest usable candidate wins. The window is 8 tokens below the position. `prompt_end` is usable only if the whole earlier prompt is a prefix; it is then capped at the prompt length − 1.
   - Media are rendered as digest markers, so two pictures of equal size differ. A tool result's served call id counts as fixed, because the two models' templates do not render it; if one does, a `served − k` position after it is off by that id's tokens.
5. **Token parity.** An absolute start on a text-only request whose served `prompt_tokens` ≠ the frozen count → VOID for that row. Its position cannot be trusted.
6. **Reuse with different bodies.** Only rows whose sent bodies are equal are judged; the rest are listed (carried chats after a first difference).
7. **"Same prefill partition".** The whole case history must be equal on both arms: conservative. Coverage counts any compared pair, cold first turns included (the spec's literal "at least one compared pair per case kind"); `compared_per_kind` is in the verdict. Counting only reused pairs would make the swap kinds VOID whenever legacy starts cold.
8. **Answer and marker checks** read `content` only, not the reasoning, which may legitimately quote the question. A media FAIL is any palette colour or shape other than the expected one; missing words are not a FAIL.
9. **Model swap.** Load `--swap-model` (default: the other parity model) and then the model back. The worker is re-checked; t2 is expected cold on every arm.
10. **Cancel.** The stream is cut after 8 content chunks, then the instrument waits up to 120 s for `summary.in_flight == 0` before the next turn.
11. **Records.**
    - One JSON per arm, written request by request, with `processes[]` inside; a resume appends a process.
    - `--resume` refuses on any differing sha or argument and reruns the incomplete case. Rows of an aborted case go to `discarded`, never graded.
    - A harness fault (an observation after the answer) reruns that one case once, then aborts.
    - Abort records are `<out>.aborted.json`, then `<out>.aborted.<k>.json`, never overwritten.
    - `--limit-cases N` writes `status: smoke`, which `compare` refuses: this is the designer's three-case legacy smoke.
12. **Capacity.**
    - Order: A1 B1 C1 A2 B2 C2, then `/v1/completions`, then D1 B3 C3 D2 A3. A3 goes last so that "the other chats lose nothing" is testable: A3, cold after A was dropped, then drops B itself.
    - The instrument computes the least recently used chat from the send order.
    - A, B and C bodies are stage 1's roster (`s34.body`: temperature 0, seed 0, `max_tokens` 1024, not strictly "short"); D is built with stage 1's sizing and media check from the same corpus (seed 3514); C t3 uses stage 1's turn-3 builder.
    - A transport error is both an abort (`.aborted.json`, no verdict file) and the "no transport error" check (rc 3).
    - `apc_max_hot` 2 and 1 are two `capacity` runs on two arms, since the registry key is checked.
13. **Video.** An uncompressed AVI sent as a local file path; the worker's `load_video` reads it with cv2. This is not exercised against a real worker yet: the three-case smoke runs alt, tool and edit, so the designer may want one media case added to the smoke. Pictures are sent as `data:image/png;base64`.
14. `MAX_TOKENS` is 4096 for parity. Seeds are `rowschema.sample_seed(rid, 0, 8720)`.

## Names the worker needs to publish for Part C

Until then, `pool_facts` reports VOID; it is tested with its own test. Every name lives in the per-request `SABLE_APC request=<id> memory {...}` line, where `<id>` is the response's own `id`, and the same object goes in the `/metrics` `apc_memory` envelope:

- `records`: a list of `{chat_id, kind, tokens}` after the request's retire. `chat_id` is the resolved chat id (the `x-session-id` value); `kind` is `"chat"`, `"branch"` or `"root"`.
- `kv_backings`: an int, the pool's distinct KV backings, retained views included.
- `losses[]`: each with **`chat_id`** and `reason` (stage 1 has only `chat_boundary`).
- The **`/v1/completions`** (batch route) request: its own memory line with `windows` from its charge (`admission`) to its end (`retire`), in stage 1's window fields. Without it, the completions check is VOID.
- Already present and used: `/health` `apc_enabled`; `/metrics` `server.apc.serial.max_hot` and `.memory_limit_bytes`; `summary.in_flight`; `usage.prompt_tokens_details.cached_tokens` (or `usage.cached_tokens`).

The constants to rename if slice A picks other names: `POOL_RECORDS`, `POOL_BACKINGS`, `LOSS_CHAT` at the top of the capacity section.
