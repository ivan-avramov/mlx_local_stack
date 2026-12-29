Round 3 of 3: re-check of the fix round. You checked an earlier candidate in this session; your copy (cwd) now has the new candidate applied, uncommitted (`git diff HEAD` against the released commit `c978de9a`; the fix alone is `../A/fix-3.diff`).

What was asked: `../A/brief-fix.md`; the specification is now v0.3, `../impl-docs/s46-m87-s3-certify.md`, part A. What was done: `../A/fix-report.md`. One statement of v0.3 was corrected after the brief: a request ALONE takes the fast kernels unless it is padded (0.28 GB beside its cache at 96K tokens, measured); only joined or padded rows pay the dequantising step.

Decide: 1. for each scope point of the brief, met or not, by a run or by the code; 2. what the fix breaks or lets pass. Look hardest at:
- contents: the new join and leave of the unquantized last layer against upstream's (`BatchKVCache.extend` / `filter`), in every order, with and without padding, at and near the floor, a side without storage, offsets and masks, the next decode steps;
- the price in time: a wider joiner raises its peers; the prompt part is given back at the first token and never twice; a joiner that fails or is cancelled before its first token leaves the peers' raises right; a row that stays alone but PADDED (after a leave) still pays the dequantising step; two prompts that arrive together; paused and resumed rows beside layered ones; a group that mixes rows priced the new way and stage 2's way;
- whether the charge can ever be below the real peak in a window, with a floor that is the whole context;
- a waiting request is looked at again when a prompt part is given back, and none starves;
- a leave that fails while a request is paused ends the whole batch, and the next request is served;
- layouts that must not change: fp16, chats on the serial and session routes, `dflash` / `eagle3`.

Your own earlier tests in `../AC/tests/`: update those that pin a figure the specification changed, each named with the line. Add one test per defect you can reproduce or behaviour left unasserted. Do not repeat the implementer's listed runs. The rules of your first brief hold unchanged (commands, no server, no real weights, no ports, writes only in `../AC/`).

Write `../AC/recheck-report.md` and end your answer with it: table of scope points; findings with file, line, a concrete failure scenario, severity (blocker: a wrong answer, a peak above the charge, or a request that never ends; major; minor); tests with class and outcome; verdict: merge, or not with the exact reason. This is the last round: name as blocker only what you would stop the merge for.
