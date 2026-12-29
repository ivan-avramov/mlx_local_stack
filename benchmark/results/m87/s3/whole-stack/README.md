# The whole stack's memory against about 48 GB, with APC on (2026-12-29 UTC, diagnostic, one run)

Question (C511): the limit of 42 (45.1 GB) covers the main model's worker alone. How much does everything this stack runs take together at its peak, as macOS charges it?

Set-up: `runserver.sh` as it ships at stack `19d571e04` (`mlx-vlm` `edd858cf`, `mlx-serve` `370edb48`), in its own worktree with an empty OpenWebUI data folder, plus what stage 4 would switch on: APC for the router's worker, `apc_max_hot: 1`, `apc_memory_limit_gb: 42`. Main model `Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed` with MTP, title model `mlx-community/Qwen2.5-1.5B-Instruct-4bit` with the embedding model beside it, OpenWebUI 0.14.3, SearXNG, OrbStack. High Power mode.
Load: five OpenWebUI chats with first messages of 4K to 30K tokens (`chat.py`), then the frozen subagent load (`agents.py`: a parent of 102K to 110K tokens and three subagents, four requests at once, eight turns: the load of the worker's highest known peak, `../subagents/`) while six more OpenWebUI chats run with titles, tags and follow-ups. All 32 agent requests and all 12 chats were answered.
Measured: the physical footprint of every process of the stack every two seconds, its lifetime peak included (`sample.py`, `memory.jsonl`).

GB (10^9):

| part | highest sample | lifetime peak |
|---|---|---|
| main model's worker | 43.3 | 43.4 |
| title and embedding model | 1.8 | 2.4 |
| container runtime with OpenWebUI and SearXNG | 3.0 at start-up, 1.7 once the main model is loaded | 3.2 (at start-up) |
| router | 0.07 | 0.07 |
| **everything at the same moment** | **46.2** | |

- **The stack stays under 48 GB.** The highest sum is 46.2 GB (above 46 in one sample of 577). If the worker, the title model and the router all reached their own peaks in the same instant as the containers' highest value beside a loaded main model, it would be 47.5 GB.
- Without the main model the stack takes 2 to 3.5 GB; after one short chat 29.5 GB.
- **The title model needs no cap.** OpenWebUI cuts what it sends for titles, tags and follow-ups to 217 to 361 tokens, whatever the length of the chat. The 3.5 GB seen earlier in the stage came from a direct request of 21,789 tokens.
- No swap was used after the run. This box has 128 GB: real memory pressure on a 64 GB machine stays untested (C506).

Not covered: documents uploaded to OpenWebUI (embedding of long texts), web search, a browser or editor (not part of the stack), and the other chat models, whose workers peaked between 24.9 and 35.3 GB on the same limit with one long chat (`../peaks/`).

Side observation, not about memory: nine of the twelve chats kept the title "New Chat". The title model answered each time, and five ordinary questions sent to OpenWebUI's title call got good titles; the script creates its chats through the API and its messages start in the middle of a technical log. Cause not established.
