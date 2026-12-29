# Why long prompts read slower than they could: the machine's power (2026-12-28, L95)

`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` as it ships (shipped cache, `mlx-vlm` `9df0f493`), one run per power mode after 15 minutes of rest: a 16K prompt, two 240K prompts back to back, a 16K prompt. GPU clock, power, temperature and fans every two seconds (`macmon`). Driver `heat.py`, data `heat-auto.json` and `heat-high.json`.

| tokens/s | Automatic | High Power | |
|---|---|---|---|
| 16K, machine cool | 752 | 772 | +3 % |
| first 240K | 309 | 386 | +25 % |
| second 240K | 285 | 367 | +29 % |
| 16K right after | 523 | 607 | +16 % |

| steady part, outside the bursts | Automatic | High Power |
|---|---|---|
| GPU clock | 1,113 MHz | 1,435 MHz |
| GPU power | 30 W | 57 W |
| chip temperature | 69 °C | 81 °C |
| fans | 3,455 rpm | 5,349 rpm |

1. **Automatic mode limits the sustained power.** Within about three minutes of full load the GPU falls from about 80 W and 1,524 MHz to about 31 W and 1,165 MHz, while the chip gets cooler (93 to 70 °C) and the fans stay at 65 % of their maximum. High Power mode lets the fans run faster and keeps nearly twice the power. The clock still falls slowly in the second prompt.
2. **A company security agent takes power as well.** It rewrites its own data for about 90 seconds at a time, about 2.5 million file events each (232 times in 54 hours, about 10 % of the time; `file-events-per-minute.txt`, read from macOS's own event history with `file-events.c`). Other tools and Spotlight react to it. The CPU then takes about 8 W more, and the GPU clock falls 18 % in Automatic and 6 % in High Power mode. Three bursts fell into each run. It is not caused by this project's files. What starts a burst is not known; the operator reported it.

One run per mode, not order-balanced: read the gain as "about a quarter", not as an exact figure. Earlier speeds in this repository were taken in Automatic mode; comparisons made within one mode stand, comparisons across modes do not. Company tools are named by group only.
