A small addition to the change you checked in this session, approved by the operator (one read, no further round). Your copy (cwd) now holds it, uncommitted beside the candidate; the addition alone is `../A/fix-4.diff`.

Why: served under 45 GB, three requests of about 85K tokens ran together, and the third was stopped after 600 s of silence (`MLX_VLM_TOKEN_QUEUE_TIMEOUT`) while its prompt was being read: `_step` sent a KeepAlive only in steps in which NO row got a token. Now each active row that got no token in a step gets one.

Judge by reading, and by at most one short test of your own (`../AC/tests/`): can a row now get a KeepAlive it must not get (a finished, failed, cancelled or paused row, a session-backed one, a distributed rank, a diffusion or speculative batch, a consumer that does not filter KeepAlive, streamed or not); can a real hang now go unnoticed that was noticed before; can the queue of a slow client grow without bound; does any other silence limit on the way (the serial route, a prompt waiting in the batch engine for its turn, a non-streamed request) still stop a prompt that is making progress.

Do not run test suites (a GPU run is in progress); no server, no real weights, no ports. Write `../AC/heartbeat-report.md` and end your answer with it: findings with file, line, scenario, severity (blocker, major, minor), and a verdict: merge or not, with the reason.
