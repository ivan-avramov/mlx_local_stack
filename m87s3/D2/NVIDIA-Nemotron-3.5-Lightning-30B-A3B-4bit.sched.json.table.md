# M87 stage 2 parity schedule: NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit

Expected start of every `apc` request (tolerance 8 tokens below the position).

| request | kind | chat id | options (the largest applies) | tokens |
|---|---|---|---|---|
| alt/A/t1 | alt | m87s2-alt-A | cold: 0 | 2514 |
| alt/B/t1 | alt | m87s2-alt-B | cold: 0 | 2497 |
| alt/A/t2 | alt | m87s2-alt-A | kept_end of alt/A/t1: served - 22 (answer differs / tool call: alt/A/t1 served - 1) | 2545 |
| alt/B/t2 | alt | m87s2-alt-B | kept_end of alt/B/t1: served - 22 (answer differs / tool call: alt/B/t1 served - 1) | 2528 |
| alt/A/t3 | alt | m87s2-alt-A | kept_end of alt/A/t2: served - 25 (answer differs / tool call: alt/A/t2 served - 1) | 2579 |
| tool/T/t1 | tool | m87s2-tool-T | cold: 0 | 654 |
| tool/T/t2 | tool | m87s2-tool-T | kept_end of tool/T/t1: served - 30 (answer differs / tool call: tool/T/t1 served - 1) | 719 |
| tool/T/t3 | tool | m87s2-tool-T | kept_end of tool/T/t2: served - 22 (answer differs / tool call: tool/T/t2 served - 1) | 750 |
| edit/X/t1 | edit | m87s2-edit-X | cold: 0 | 3172 |
| edit/X/t2 | edit | m87s2-edit-X | kept_end of edit/X/t1: 3195 (answer differs / tool call: edit/X/t1 served - 1) | 3217 |
| edit/X/t3 | edit | m87s2-edit-X | before user 2 of edit/X/t2: 3195; kept_end of edit/X/t1: 3195 (answer differs / tool call: edit/X/t1 served - 1) | 3219 |
| regen/X/t1 | regen | m87s2-regen-X | cold: 0 | 3180 |
| regen/X/t2 | regen | m87s2-regen-X | kept_end of regen/X/t1: 3200 (answer differs / tool call: regen/X/t1 served - 1) | 3222 |
| regen/X/t2r | regen | m87s2-regen-X | prompt_end of regen/X/t2: 3221; kept_end of regen/X/t1: 3200 (answer differs / tool call: regen/X/t1 served - 1) | 3222 |
| branch/X/t1 | branch | m87s2-branch-X | cold: 0 | 3173 |
| branch/X/t2 | branch | m87s2-branch-X | kept_end of branch/X/t1: 3195 (answer differs / tool call: branch/X/t1 served - 1) | 3217 |
| branch/X/t3 | branch | m87s2-branch-X | before user 2 of branch/X/t2: 3195; kept_end of branch/X/t1: 3195 (answer differs / tool call: branch/X/t1 served - 1) | 3219 |
| branch/X/t4 | branch | m87s2-branch-X | kept_end of branch/X/t2: 3239 (answer differs / tool call: branch/X/t2 served - 1); before user 2 of branch/X/t3: 3195 | 3264 |
| missing_id/X/t1 | missing_id | (none) | cold: 0 | 3148 |
| missing_id/X/t2 | missing_id | (none) | kept_end of missing_id/X/t1: 3169 (answer differs / tool call: missing_id/X/t1 served - 1) | 3191 |
| swap/X/t1 | swap | m87s2-swap-X | cold: 0 | 3202 |
| swap/X/t2 | swap | m87s2-swap-X | cold: 0 | 3247 |
| shared_system/S/t1 | shared_system | m87s2-shared_system-S | cold: 0 | 6420 |
| shared_system/U/t1 | shared_system | m87s2-shared_system-U | before user 1 of shared_system/S/t1: 4615 | 6393 |
| shared_system/S/t2 | shared_system | m87s2-shared_system-S | kept_end of shared_system/S/t1: 6441 (answer differs / tool call: shared_system/S/t1 served - 1) | 6463 |
| shared_system/U/t2 | shared_system | m87s2-shared_system-U | kept_end of shared_system/U/t1: 6415 (answer differs / tool call: shared_system/U/t1 served - 1) | 6437 |
| same_id/P/t1 | same_id | m87s2-same_id | cold: 0 | 2475 |
| same_id/Q/t1 | same_id | m87s2-same_id | cold: 0 | 2477 |
| same_id/P/t2 | same_id | m87s2-same_id | kept_end of same_id/P/t1: 2498 (answer differs / tool call: same_id/P/t1 served - 1) | 2520 |
| same_id/Q/t2 | same_id | m87s2-same_id | kept_end of same_id/Q/t1: 2500 (answer differs / tool call: same_id/Q/t1 served - 1) | 2522 |
| cancel/C/t1 | cancel | m87s2-cancel-C | cold: 0 | 3174 |
| cancel/C/t2 | cancel | m87s2-cancel-C | prompt_end of cancel/C/t1: 3173; before user 1 of cancel/C/t1: 358 | 3219 |
| crossing/L/t1 | crossing | m87s2-crossing-L | cold: 0 | 57341 |
| crossing/L/t2 | crossing | m87s2-crossing-L | kept_end of crossing/L/t1: 57364 (answer differs / tool call: crossing/L/t1 served - 1) | 69603 |
