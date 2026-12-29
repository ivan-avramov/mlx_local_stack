# M87 stage 3, part D 3: the coding tasks of tg1 with the shipped cache and with APC

`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`, 43 tasks, two sessions with other seeds and loads (`s1`, `s2`) and five tasks repeated on a fresh load (`reload`), 2026-12-28. Both arms run `mlx-vlm` `334da343` and `mlx-serve` `370edb48`; their registries differ in the two APC keys alone (`apc_max_hot: 1`, `apc_memory_limit_gb: 42`). Stack commits `a9518304c` (shipped) and `dba920928` (APC).

**PASS by the rule of the specification (C173, both sessions together): no difference in any task.** A loss above 6.7 points is ruled out.

| | shipped cache | APC |
|---|---|---|
| `s1`, solved (`acc_strict@budget`) | 43 of 43 | 43 of 43 |
| `s2`, solved | 43 of 43 | 43 of 43 |
| `reload`, solved | 5 of 5 | 5 of 5 |
| budget hits, timeouts, turn caps | 0 | 0 |
| tasks that end differently | | 0 |
| wall time `s1` + `s2` | 18,011 s | 18,904 s |

All 43 tasks are solved by both, so this set cannot show an improvement, and a small loss only through the transcripts:

- **Every message with the same input is the same to the byte:** 449 of 449 (227, 197 and 25).
- In 59 of the 86 tasks the two paths part. The first difference is always the result of a shell command, never a model answer: test times ("0.001s" and "0.000s"), in one case object addresses. After that the inputs differ, and the messages can no longer be compared one by one.

**Time.** APC took 5 % longer over the 86 tasks, with 649 requests against 620, because the paths differ. In the 29 tasks with equal token counts in every request it took 2.5 % longer in total (median 0.6 %). The arms ran one after the other, not in turns, so this is an observation, not a measured difference; part B is the speed measurement.

## Code quality: no loss seen by two blind judges

Both caches solve all 86 tasks. In 58 the final code is the same to the byte; the other 28 pairs went to `gpt-5.6-sol-high` (Cursor `2026.12.15-99da7c2`) and `claude-opus-5-5` (Claude Code 2.1.358), blind, both orders, scored for APC with the length taken out (0.5 = no preference).

| | pairs | score for APC | 95 % interval |
|---|---|---|---|
| both sessions | 27 | 0.60 | 0.43 to 0.76 |
| `s1` / `s2` | 12 / 15 | 0.53 / 0.66 | 0.27 to 0.82 / 0.42 to 0.86 |
| `gpt-5.6-sol-high` / `claude-opus-5-5` | 27 | 0.56 / 0.64 | 0.37 to 0.73 / 0.47 to 0.81 |

A wash: every interval includes 0.5. One pair is left out because one of its four verdicts came back without a choice. The first start of `claude-opus-5-5` failed before it read a packet (its agent was not found); the second gave all 56 verdicts. Files: `panel.py`, `panel-frozen.json` (rubric, pairs, hashes), `panel-verdicts.jsonl`, `panel-score.json`.

Raw transcripts: `runs.jsonl` names, for each of the 192 rows (182 long, 10 smoke), its run id and its folder on the `evidence` branch (`opencode_transcripts/…`: events, transcript, grades, final tree). The stage's other raw records are there under `m87s3/`.
