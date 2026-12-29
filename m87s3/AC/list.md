# Checker's list (written from the specification alone, before opening the candidate)

Source: s46 Part A items 1-6, A1, T1, T2, plus the brief's strict-mode threats.

## Behaviour to test (on the released class loaded as an old module = oracle, and on a plain-array model of rows)
1. Contents after join / leave equal the released code's: used storage, padding, offsets, position index, mask, codecs, next token; and after one decode step; token ids that follow.
2. Orderings: shorter joins longer, longer joins shorter, first/middle/last leaves, leave of the last row (batch without rows), padded survivor left alone, nearly-full row joins, leave then another join. Every TurboQuant state type, with and without a floor.
3. Capacity: group storage never exceeds the full-length floor per row while positions fit it; at floor-1, floor, floor+1 positions; short row left behind after a join of nearly full rows (2487/2560 under 2048 case) does not keep 1.25 floors.
4. Peak: during join/leave and first decode step, extra memory beside group <= few copies of one layer; old layers released (incoming batch's cache list, the donor list, unevaluated `_next_tokens`, a resumed checkpoint, the finished prompt batch). Measured with mx peak memory on sizes where a whole cache is >> a layer.
5. Charge (apc_admission): >= measured peak at every window; every term re-derived (join, leave, step copy, just-left row), for N=1..4 rows, any ordering, including a row ending in the next step, join with unevaluated tokens, cancel in same pass as join, paused/resumed around join.
6. Failure injection at first and last layer of a join and of a leave: requests of that batch all get the error; engine dropped at once; no filter/evaluate of half-changed batch afterwards; charges and references released; idle chats in pool untouched; next request served; with a waiting request. Also rows failing via isolate_row_errors (not engine-led leave).
7. Join with a side that holds rows but no storage: refused before anything changes (state unchanged).
8. Not changed: serial/session chats, fp16 layout and charge, pause (copy first; charge unchanged), single request alone, APC off.
9. Mixed models: layers mixing packed KV and recurrent state (ArraysCache) join/leave.
10. T1: a joined row never reads another row's or shifted state (compare per-row keys/values dequantized against independent per-row arrays). T2: charge not below real peak.
11. Randomised schedule with fixed seeds of joins/steps/leaves compared with old code and plain-array model; peak, capacity, charge checked after every change.
12. Old layers kept alive by hidden reference (weakref / gc / mx memory) so that peak returns on real sizes.

## Defects I expect to look for
- Reference to old layers retained (donor list, closures, `_next_tokens` graph) -> peak back to 3N-2.
- Capacity allocation >1 floor after join/leave.
- Charge formula missing a term in some ordering (e.g. leave then step, N>=3).
- Half-changed batch reused after failure.
- Changes leaking to fp16 layout / chats / APC off.
