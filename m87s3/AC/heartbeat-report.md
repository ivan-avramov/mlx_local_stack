# Heartbeat addition (fix-4): read and one test

Scope: `mlx_vlm/server/generation.py`, `_step`, around line 5108. Each active row that got no response in the step now gets one `KeepAlive`, instead of every row only when the step had no responses at all. I did not run suites. I ran one short test of my own, `../AC/tests/test_m87s3_heartbeat.py`, which passes.

## What I checked

| Question | Answer |
|---|---|
| A finished row gets a KeepAlive? | No. A finishing response is in `served`, and `_emit_responses` deletes the row from `active` (line 5214) before the loop. My test: its queue holds the token, then `None`, no KeepAlive. |
| A failed row? | No. Its response carries the uid, and `_end_request` pops it from `active` (line 5127). A failure raised by `engine.next` is handled before the loop (return or raise). My test: only the error. |
| A cancelled row? | The cancellation drain removes the row from `active` (2012, 4601) before `_step` runs. A row cancelled between the drain and the loop would get one ping into a queue nobody reads. Harmless. |
| A paused row? | The suspend path deletes it from `active` (4239) before the step. |
| A session-backed row? | Skipped by `isinstance(rqueue, InferenceSession)`, as before. |
| A distributed rank? | Before: every rank pinged every row when a step had no responses. Now it also pings the rows without a response when others have one. `_publish` runs the same on all ranks, and the consumers are the same iterators, so it is the same type of ping. No new type of item. |
| A diffusion or speculative batch? | Diffusion runs through its own function, not `_step`. A speculative row that gets no token in a round now gets a ping. Both consumers filter KeepAlive (`_TokenIterator.__next__`, line 1811; the cached iterator, line 2641), and they already had to, because the old code could send one in any empty step. |
| A consumer that does not filter KeepAlive, streamed or not? | Every reader of a batch row's queue goes through one of those two iterators, whether the request streams or not (streaming only changes what happens after the iterator). The old code sent KeepAlives to the same queues. I found no other `rqueue.get` on a batch row. |
| A hang that went noticed before and is not now? | Partly, see F1. |
| Unbounded queue for a slow client? | See F2. |
| Other silence limits | See F3. |

## Findings

**F1: minor. `generation.py:5108-5121`.** Scenario: a row that the engine has lost (its uid is still in `active`, but no longer in the prompt batch, the unprocessed list or the decode batch) beside decoding peers. Before the change that row's client stopped after 600 s of silence, because the peers' tokens suppressed pings. Now it gets a ping every step for as long as any peer runs, so its client waits as long as the batch stays busy. A hang with no peers decoding is still noticed, as is a hung `_step`, which sends nothing. I found no code path that loses a row this way; `_end_request` and the finish path pop `active`. The cost is defence in depth, not a known failure. Cheap fix: ping only a uid the engine still holds.

**F2: minor. Same lines.** A row in prefill gets one ping per `_step`. In phased mode each step includes a bounded prefill chunk, so the rate is one per chunk. For a row that waits in the engine's queue (behind the batch size) the step is a plain decode step, so the rate is the peers' decode rate, tens per second. The two iterators drain it as fast as it comes, so the queue stays near empty. If a consumer is stuck (a thread blocked, a closed iterator whose request is cancelled only later), the queue grows by the step rate until the row is cancelled or ends: small objects, bounded by the request's life, no new unbounded source. Peers' tokens already grow a queue the same way. A throttle (at most one per second per row) would remove it.

**F3: no finding.** `_TokenIterator` (1766-1815) resets its 600 s deadline on a KeepAlive, so the stopped third request is fixed for batch rows. The cached iterator's 60 s limit (`TOKEN_QUEUE_TIMEOUT_SECS`) is likewise reset. The serial route has its own heartbeat (1660, `CACHED_PATH_HEARTBEAT_INTERVAL_SECS`, 10 s) and the cached path a timer thread (2996), neither touched by this change. A prompt waiting in the batch engine for its turn is in `active` and now gets pings while peers decode. Before, it stopped after 600 s; now it does not (the same lost-row trade as F1, but for a legitimate wait). A non-streamed request uses the same iterator. I found no other silence limit on the way.

## Verdict

**Merge.** No row that must not get a KeepAlive gets one; the consumers filter it. The cost is a weaker timeout for a row the engine has lost (F1) and a per-step ping rate that follows the peers' decode rate (F2). Neither is a blocker; I would take the "ping only rows the engine still holds" guard as a follow-up.
