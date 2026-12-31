# M87 stage 2 parity schedule: Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed

Expected start of every `apc` request (tolerance 8 tokens below the position).

| request | kind | chat id | options (the largest applies) | tokens |
|---|---|---|---|---|
| alt/A/t1 | alt | m87s2-alt-A | cold: 0 | 2447 |
| alt/B/t1 | alt | m87s2-alt-B | cold: 0 | 2437 |
| alt/A/t2 | alt | m87s2-alt-A | kept_end of alt/A/t1: served - 21 (answer differs / tool call: alt/A/t1 served - 1) | 2479 |
| alt/B/t2 | alt | m87s2-alt-B | kept_end of alt/B/t1: served - 21 (answer differs / tool call: alt/B/t1 served - 1) | 2469 |
| alt/A/t3 | alt | m87s2-alt-A | kept_end of alt/A/t2: served - 24 (answer differs / tool call: alt/A/t2 served - 1) | 2514 |
| tool/T/t1 | tool | m87s2-tool-T | cold: 0 | 637 |
| tool/T/t2 | tool | m87s2-tool-T | kept_end of tool/T/t1: served - 29 (answer differs / tool call: tool/T/t1 served - 1) | 705 |
| tool/T/t3 | tool | m87s2-tool-T | kept_end of tool/T/t2: served - 21 (answer differs / tool call: tool/T/t2 served - 1) | 737 |
| edit/X/t1 | edit | m87s2-edit-X | cold: 0 | 3103 |
| edit/X/t2 | edit | m87s2-edit-X | kept_end of edit/X/t1: 3128 (answer differs / tool call: edit/X/t1 served - 1) | 3149 |
| edit/X/t3 | edit | m87s2-edit-X | before user 2 of edit/X/t2: 3128; kept_end of edit/X/t1: 3128 (answer differs / tool call: edit/X/t1 served - 1) | 3151 |
| regen/X/t1 | regen | m87s2-regen-X | cold: 0 | 3121 |
| regen/X/t2 | regen | m87s2-regen-X | kept_end of regen/X/t1: 3143 (answer differs / tool call: regen/X/t1 served - 1) | 3164 |
| regen/X/t2r | regen | m87s2-regen-X | prompt_end of regen/X/t2: 3163; kept_end of regen/X/t1: 3143 (answer differs / tool call: regen/X/t1 served - 1) | 3164 |
| branch/X/t1 | branch | m87s2-branch-X | cold: 0 | 3095 |
| branch/X/t2 | branch | m87s2-branch-X | kept_end of branch/X/t1: 3119 (answer differs / tool call: branch/X/t1 served - 1) | 3140 |
| branch/X/t3 | branch | m87s2-branch-X | before user 2 of branch/X/t2: 3119; kept_end of branch/X/t1: 3119 (answer differs / tool call: branch/X/t1 served - 1) | 3142 |
| branch/X/t4 | branch | m87s2-branch-X | kept_end of branch/X/t2: 3164 (answer differs / tool call: branch/X/t2 served - 1); before user 2 of branch/X/t3: 3119 | 3188 |
| missing_id/X/t1 | missing_id | (none) | cold: 0 | 3095 |
| missing_id/X/t2 | missing_id | (none) | kept_end of missing_id/X/t1: 3119 (answer differs / tool call: missing_id/X/t1 served - 1) | 3140 |
| swap/X/t1 | swap | m87s2-swap-X | cold: 0 | 3115 |
| swap/X/t2 | swap | m87s2-swap-X | cold: 0 | 3161 |
| shared_system/S/t1 | shared_system | m87s2-shared_system-S | cold: 0 | 6282 |
| shared_system/U/t1 | shared_system | m87s2-shared_system-U | before user 1 of shared_system/S/t1: 4523 | 6260 |
| shared_system/S/t2 | shared_system | m87s2-shared_system-S | kept_end of shared_system/S/t1: 6305 (answer differs / tool call: shared_system/S/t1 served - 1) | 6326 |
| shared_system/U/t2 | shared_system | m87s2-shared_system-U | kept_end of shared_system/U/t1: 6284 (answer differs / tool call: shared_system/U/t1 served - 1) | 6305 |
| same_id/P/t1 | same_id | m87s2-same_id | cold: 0 | 2427 |
| same_id/Q/t1 | same_id | m87s2-same_id | cold: 0 | 2423 |
| same_id/P/t2 | same_id | m87s2-same_id | kept_end of same_id/P/t1: 2452 (answer differs / tool call: same_id/P/t1 served - 1) | 2473 |
| same_id/Q/t2 | same_id | m87s2-same_id | kept_end of same_id/Q/t1: 2448 (answer differs / tool call: same_id/Q/t1 served - 1) | 2469 |
| image_think/I/t1 | image_think | m87s2-image_think-I | cold: 0 | 295 |
| image_think/I/t2 | image_think | m87s2-image_think-I | kept_end of image_think/I/t1: served - 22 (answer differs / tool call: image_think/I/t1 served - 1) | 326 |
| image_think/I/t3 | image_think | m87s2-image_think-I | kept_end of image_think/I/t2: served - 22 (answer differs / tool call: image_think/I/t2 served - 1) | 357 |
| image_nothink/J/t1 | image_nothink | m87s2-image_nothink-J | cold: 0 | 298 |
| image_nothink/J/t2 | image_nothink | m87s2-image_nothink-J | kept_end of image_nothink/J/t1: served - 24 (answer differs / tool call: image_nothink/J/t1 served - 0) | 329 |
| image_swap/K/t1 | image_swap | m87s2-image_swap-K | cold: 0 | 291 |
| image_swap/K/t2 | image_swap | m87s2-image_swap-K | before user 1 of image_swap/K/t1: 244 | 322 |
| image_swap/K/t3 | image_swap | m87s2-image_swap-K | kept_end of image_swap/K/t2: served - 24 (answer differs / tool call: image_swap/K/t2 served - 0) | 354 |
| image_swap/M/t1 | image_swap | m87s2-image_swap-M | cold: 0 | 288 |
| image_swap/M/t2 | image_swap | m87s2-image_swap-M | before user 1 of image_swap/M/t1: 243 | 319 |
| video/V/t1 | video | m87s2-video-V | cold: 0 | 289 |
| video/V/t2 | video | m87s2-video-V | kept_end of video/V/t1: served - 22 (answer differs / tool call: video/V/t1 served - 1) | 320 |
| video/V/t3 | video | m87s2-video-V | before user 1 of video/V/t1: 244 | 291 |
| cancel/C/t1 | cancel | m87s2-cancel-C | cold: 0 | 3096 |
| cancel/C/t2 | cancel | m87s2-cancel-C | prompt_end of cancel/C/t1: 3095; before user 1 of cancel/C/t1: 353 | 3142 |
| crossing/L/t1 | crossing | m87s2-crossing-L | cold: 0 | 57343 |
| crossing/L/t2 | crossing | m87s2-crossing-L | kept_end of crossing/L/t1: 57368 (answer differs / tool call: crossing/L/t1 served - 1) | 69307 |
