"""M87 stage 2 served instrument: parity (Part P) and capacity (Part C) of `docs/specs/s45-m87-s2-measure.md` v0.3, measuring
criteria 2 and 3 of `docs/specs/s44-m87-s2-parity.md` v0.6. It checks what a client sees (usage, timings, /metrics, /health)
plus the worker's memory lines; it reuses `m86_w4_served.Live` (through stage 1's `M87Live`), the ownership, power and
record helpers unchanged.

  freeze          --model <registry name> --out <schedule.json> [--registry <main_models.yaml>] [--tokenizer-factory m:c]
                  writes <schedule.json>, its media under <schedule.json>.media/ and <schedule.json>.table.md (the
                  expected start of every request); the same inputs give the same bytes
  run             --arm legacy|apc|apc-cold|old --arm-worktree <dir> --model <name> --schedule <s> --out <arm.json>
                  [--vlm-pin P] [--serve-pin P] [--session-max N] [--apc-max-hot N] [--apc-memory-limit-gb G]
                  [--swap-model <name>] [--cases a,b,c] [--timeout S] [--ready-timeout S] [--worker-log P]
                  [--witness] (arm apc only: Part S, the witness `m87_s2_witness.py` loaded into the worker)
                  (no resume: an aborted arm is run again from the start; `--cases` records a smoke, never graded)
  compare         --schedule <s> --legacy <f> --apc <f> [--apc-cold <f>] [--old <f>] --out <verdict.json>
                  (refuses a witnessed record)
  witness-verdict --schedule <s> --witnessed <f> [--witnessed <f>] --apc <f> [--apc <f>] --out <verdict.json>
                  Part S: every witnessed record against the unwitnessed apc record of the same build and settings
  freeze-capacity --s1-capacity <stage 1 capacity roster> --out <capacity.json> [--repo <stack>] [--tokenizer-factory m:c]
                  [--extra-record <kind:chat_id>]...
  capacity        --arm-worktree <dir> --capacity <c> --vlm-pin P --serve-pin P --apc-max-hot 2|1
                  [--apc-memory-limit-gb 45] --out <cap.json> [--timeout S] [--ready-timeout S] [--worker-log P]

Exit codes. freeze / freeze-capacity: 0 written, 2 refused. run: 0 recorded; 2 refused before launch; 1 aborted after
launch (transport, ownership, a changed worker): <out>.aborted.json, never graded. compare / witness-verdict / capacity: 0 PASS, 3 FAIL,
4 VOID, 2 refused (records inconsistent); capacity: 1 aborted on an ownership fault, 3 on a transport error (a check).

M87 stage 3 (part D 2 of `docs/specs/s46-m87-s3-certify.md`): all five served chat models. A text-only model
(`TEXT_ONLY_MODELS`) freezes a schedule without the media cases; what does not apply (those kinds and the `old`
swapped-picture control, shown on the vision models) is written into the schedule (`not_applicable`) and named in the
verdict. The other models' schedules are byte-identical to stage 2's. `compare` counts apart compared warm, compared cold
only and listed, and a listed answer must still pass its own check (planted code, picture, the tool called with its
arguments). `witness-verdict` counts how the reused rows had been written (`rows_below_written_by`: prefill, replay,
decode = generated) and names every request that reused a generated row.
"""
from __future__ import annotations

import argparse
import base64
import functools
import json
import os
import random
import re
import struct
import sys
import time
import zlib
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import m86_w4_served as W  # noqa: E402
from bench import m87_s1_served as S1  # noqa: E402
from bench import paths  # noqa: E402
from bench import rowschema  # noqa: E402
from bench import s34_carry_over as s34  # noqa: E402
from bench.s34_carry_over import Refused, Transport, canon, portable, scrub, sha256_bytes, sha256_file  # noqa: E402

SCRIPT_SHA256 = sha256_bytes(Path(__file__).read_bytes())
Abort = W.Abort
MODELS = ("Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed", "Ornith-1.0-35B-mlx-uniform-4bit",
          "NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit", "Qwen3.8-27B-mlx-uniform-4bit", "Qwen3.6-27B-Opus-Distill-OptiQ-4bit")
CAP_MODEL = MODELS[0]
TEXT_ONLY_MODELS = ("NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit",)       # reads text only (no vision capability)
MEDIA_KINDS = ("image_think", "image_nothink", "image_swap", "video")
TEXT_ONLY_CONTROLS = ("old: the swapped-picture known positive (image_swap); shown on the vision models",)
TEXT_ONLY_WITNESS_WAYS = ("after_medium",)       # stage 3 (Sol 11): a restore with media below it needs media
ARMS = ("legacy", "apc", "apc-cold", "old")
APC_ARMS = ("apc", "apc-cold")
DEFAULT_PINS = {"legacy": {"vlm": "c522fa28", "serve": "370edb4"}, "old": {"vlm": "24232dcb", "serve": "370edb4"}}
SESSION_MAX = 16             # legacy / old: large enough that a case drops nothing (the daily driver has 2)
APC_ENV = {"APC_ENABLED": "1", "MLX_VLM_SERIAL_TEXT_APC": "1", "APC_DEFAULT_TENANT": "m87s2", "APC_DISK_ENABLED": "0"}
APC_FLAGS = ("--apc-max-hot", "--apc-memory-limit-gb")
SESSION_HEADER = s34.SESSION_HEADER
SCHEMA_SCHEDULE, SCHEMA_ARM, SCHEMA_VERDICT = "m87-s2-schedule/1", "m87-s2-arm/1", "m87-s2-verdict/1"
SCHEMA_CAPACITY, SCHEMA_CAPACITY_RESULT = "m87-s2-capacity/1", "m87-s2-capacity-result/1"
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_VOID = 0, 1, 2, 3, 4
VERDICT_RC = {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "VOID": EXIT_VOID}
MAX_TOKENS = 4096
SEED_BASE = 8720
TOL = 8                      # expected-start window [position - TOL, position]: the generation prompt / turn header
COLD_SLACK = 64              # a cold request's longest common prefix with any earlier request of its case, at most
SENTINEL = "\u2400"          # a message content no real message starts with: ends a rendering at a message boundary
GATE_T = W.GATE_T
CROSS_T1, CROSS_T2 = GATE_T - MAX_TOKENS - 2048, GATE_T + 2048
CANCEL_AFTER_CHUNKS = 8
CANCEL_SETTLE_S = 120
ROUTE_WAIT_S = 10            # apc arms: how long a request's route line may lag its response
REQUEST_TIMEOUT_S = S1.REQUEST_TIMEOUT_S
REUSE_MIN = s34.REUSE_MIN_FRAC
LIMIT_GB = 45
SEP = s34.SEP
# Part S: the witness and the one directory `run --witness` adds to the worker's PYTHONPATH (it holds nothing else)
WITNESS_FILE = Path(__file__).resolve().parent / "m87_s2_witness.py"
WITNESS_HOOK = Path(__file__).resolve().parent / "m87s2_witness_hook"
WITNESS_RE = re.compile(r"SABLE_M87S2_WITNESS (\{.*\})\s*$")
WITNESS_WAYS = ("live", "live_cut", "apc", "copy", "after_replay", "after_cancel", "after_medium")
WITNESS_POSITIVES = ("later_recurrent", "kv_row", "metadata")
SCHEMA_WITNESS_VERDICT = "m87-s2-witness-verdict/1"
lcp, say = S1.lcp, s34.say
fault = functools.partial(S1.InstrumentFault, "observation")     # a harness fault: reruns the case, never the leg

# =========================================================================================================== media (stdlib)
COLOURS = {"red": (220, 30, 30), "green": (30, 170, 60), "blue": (40, 70, 220), "yellow": (235, 200, 20)}
SHAPES = ("square", "circle")
# words an answer may name instead of the right one (white is the background, never a wrong colour)
OTHER = {"colour": {"orange", "purple", "pink", "black", "brown", "grey", "gray", "violet", "cyan", "magenta"},
         "shape": {"triangle", "rectangle", "oval", "star", "diamond", "hexagon", "ring", "dot", "ellipse"}}
IMG, VID, VID_FRAMES, VID_FPS = 224, 112, 8, 2


def _canvas(size, colour, shape, cx, cy, r) -> list:
    fg, rows = COLOURS[colour], []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            inside = (abs(x - cx) <= r and abs(y - cy) <= r) if shape == "square" else (x - cx) ** 2 + (y - cy) ** 2 <= r * r
            row += bytes(fg if inside else (255, 255, 255))
        rows.append(bytes(row))
    return rows


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def png(colour: str, shape: str) -> bytes:
    rows = _canvas(IMG, colour, shape, IMG // 2, IMG // 2, IMG // 4)
    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", IMG, IMG, 8, 2, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b""))


def _ck(tag: bytes, data: bytes) -> bytes:
    return tag + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) % 2 else b"")


def _lst(kind: bytes, data: bytes) -> bytes:
    return _ck(b"LIST", kind + data)


def avi(colour: str, shape: str) -> bytes:
    """An uncompressed (24-bit DIB) AVI: the shape moves left to right over VID_FRAMES frames at VID_FPS."""
    n, w = VID_FRAMES, VID
    frames = []
    for i in range(n):
        rows = _canvas(w, colour, shape, w // 6 + i * (2 * w // 3) // (n - 1), w // 2, w // 8)
        frames.append(b"".join(bytes(v for j in range(0, len(r), 3) for v in (r[j + 2], r[j + 1], r[j]))
                               for r in reversed(rows)))       # DIB: bottom-up rows, BGR
    size = w * w * 3
    avih = struct.pack("<10I4I", 1_000_000 // VID_FPS, size * VID_FPS, 0, 0x10, n, 0, 1, size, w, w, 0, 0, 0, 0)
    strh = b"vids" + b"DIB " + struct.pack("<IHHIIIIIIiI4h", 0, 0, 0, 0, 1, VID_FPS, 0, n, size, -1, 0, 0, 0, w, w)
    strf = struct.pack("<IiiHHIIiiII", 40, w, w, 1, 24, 0, size, 0, 0, 0, 0)
    hdrl = _lst(b"hdrl", _ck(b"avih", avih) + _lst(b"strl", _ck(b"strh", strh) + _ck(b"strf", strf)))
    movi_body, idx, off = b"", b"", 4
    for f in frames:
        movi_body += _ck(b"00db", f)
        idx += b"00db" + struct.pack("<III", 0x10, off, len(f))
        off += 8 + len(f)
    body = b"AVI " + hdrl + _lst(b"movi", movi_body) + _ck(b"idx1", idx)
    return b"RIFF" + struct.pack("<I", len(body)) + body


# ================================================================================================================ the cases
WORDS = ("the river morning signal garden window copper engine paper winter market station letter forest bridge "
         "orange silver valley harbour lantern pocket ladder candle meadow thunder pebble basket mirror rocket "
         "number seven twelve forty quiet narrow early golden hollow simple careful gentle sudden distant "
         "walks finds carries opens builds counts paints follows reaches keeps turns holds watches answers "
         "under over between beside after before during through toward around within").split()


def filler(seed: int, n_words: int) -> str:
    rng, out = random.Random(seed), []
    while len(out) < n_words:
        s = [rng.choice(WORDS) for _ in range(rng.randint(8, 16))]
        s[0], s[-1] = s[0].capitalize(), s[-1] + "."
        out += s
    return " ".join(out[:n_words])


def marker(case: str, chat: str) -> str:
    return "REF-" + sha256_bytes(f"{case}/{chat}".encode())[:6].upper()


def fact(case: str, chat: str) -> str:
    """The code planted in a text chat's passage (its reused part): no request or fixed answer repeats it."""
    return "KEY-" + sha256_bytes(f"fact/{case}/{chat}".encode())[:6].upper()


def q_text(mk: str) -> str:
    return f"In one sentence, what is the passage about? Begin your answer with this chat's reference code {mk}."


FACT_Q = "What is the key the passage states? Reply with the key only."


def asst(mk: str) -> dict:
    return {"role": "assistant", "content": f"{mk}: the passage describes a sequence of ordinary events."}


FOLLOW = ("Name one object the passage mentions. Reply in at most five words.",
          "Name one more object from the passage. Reply in at most five words.",
          "Instead, name the season the passage suggests. Reply in at most five words.",
          "Back to the objects: name a third one. Reply in at most five words.")
MEDIA_Q = "What colour is the shape, and what shape is it? Answer with two words, colour then shape."
MEDIA_AGAIN = "Look again and answer once more: colour, then shape, two words."
TOOLS = s34.TOOLS
TOOL_USER = "Call the get_weather tool for Paris. Then answer in one sentence whether to take an umbrella."
TOOL_RESULT = json.dumps({"city": "Paris", "temp_c": 18, "sky": "clear"})
TOOL_T3 = "Is that warmer than 10 degrees? Answer yes or no."
PLACEHOLDER_CALL = {"id": "call_m87s2_0", "type": "function",
                    "function": {"name": "get_weather", "arguments": json.dumps({"city": "Paris"})}}


def sys_msg(seed: int, words: int) -> dict:
    return {"role": "system", "content": "You are a careful assistant. Background notes follow.\n\n" + filler(seed, words)}


def user(text: str, media: list | None = None) -> dict:
    if not media:
        return {"role": "user", "content": text}
    return {"role": "user", "content": [*({"media": m} for m in media), {"type": "text", "text": text}]}


def passage(case: str, chat: str, seed: int, words: int) -> dict:
    w, h = filler(seed, words).split(" "), words // 2
    return user("Here is a passage:\n\n" + " ".join(w[:h]) + f" The key of this passage is {fact(case, chat)}. "
                + " ".join(w[h:]) + "\n\n" + q_text(marker(case, chat)))


def carry(rid: str, tool: bool = False) -> dict:
    return {"role": "assistant", "carry": rid, **({"tool": True} if tool else {})}


def R(case, chat, turn, msgs, expect=(), *, cid=True, tools=None, think=True, cancel=False, swap=False, answer=None,
      old_answer=None, kind=None, asks_fact=False) -> dict:
    return {"rid": f"{case}/{chat}/t{turn}", "case": case, "kind": kind or case, "chat": chat, "turn": str(turn),
            "chat_id": (f"m87s2-{case}-{chat}" if cid is True else cid), "messages": msgs, "tools": tools,
            "thinking": think, "cancel": cancel, "swap_before": swap, "expect_from": [list(e) for e in expect],
            "answer": answer, "old_answer": old_answer, "fact": fact(case, chat) if asks_fact else None,
            "asks_marker": str(turn) == "1" and isinstance(msgs[-1].get("content"), str)
                           and marker(case, chat) in msgs[-1]["content"]}


def build_cases(cross_words: tuple = (0, 0), text_only: bool = False) -> list:
    """The case table, in send order (each case runs on a fresh cache). `expect_from`: the candidate boundaries the
    request may continue from -- (`kept_end`, rid), (`prompt_end`, rid), (`anchor`, rid, k = before rid's k-th user
    turn); none: cold. Freeze resolves the largest usable one into a position. `text_only` (stage 3): without the
    MEDIA_KINDS cases, the rest unchanged."""
    if text_only:
        return [r for r in build_cases(cross_words) if r["kind"] not in MEDIA_KINDS]
    rq = []
    # two chats alternating (served replies carried)
    a1, b1 = [sys_msg(1, 300), passage("alt", "A", 11, 1800)], [sys_msg(2, 300), passage("alt", "B", 12, 1800)]
    again = "Once more: " + FACT_Q
    rq += [R("alt", "A", 1, a1), R("alt", "B", 1, b1),
           R("alt", "A", 2, a1 + [carry("alt/A/t1"), user(FACT_Q)], [("kept_end", "alt/A/t1")], asks_fact=True),
           R("alt", "B", 2, b1 + [carry("alt/B/t1"), user(FACT_Q)], [("kept_end", "alt/B/t1")], asks_fact=True),
           R("alt", "A", 3, a1 + [carry("alt/A/t1"), user(FACT_Q), carry("alt/A/t2"), user(again)],
             [("kept_end", "alt/A/t2"), ("kept_end", "alt/A/t1")], asks_fact=True)]
    # tool-call turns (served calls carried)
    t1 = [sys_msg(3, 300), user(TOOL_USER)]
    t2 = t1 + [carry("tool/T/t1", tool=True), {"role": "tool", "carry_call": "tool/T/t1", "content": TOOL_RESULT}]
    rq += [R("tool", "T", 1, t1, tools=TOOLS), R("tool", "T", 2, t2, [("kept_end", "tool/T/t1")], tools=TOOLS),
           R("tool", "T", 3, t2 + [carry("tool/T/t2"), user(TOOL_T3)], [("kept_end", "tool/T/t2")], tools=TOOLS)]
    # the remaining text cases carry FIXED assistant text
    for case, s in (("edit", 4), ("regen", 5), ("branch", 6), ("missing_id", 7), ("swap", 8)):
        h1 = [sys_msg(s, 300), passage(case, "X", 20 + s, 2400)]
        mid = case == "missing_id"
        h2 = h1 + [asst(marker(case, "X")), user(FACT_Q if mid else FOLLOW[0])]
        rq += [R(case, "X", 1, h1, cid=not mid or None)]
        if case == "swap":        # the worker is replaced by the swap: both arms read from the start
            rq += [R(case, "X", 2, h2, swap=True)]
            continue
        rq += [R(case, "X", 2, h2, [("kept_end", f"{case}/X/t1")], cid=not mid or None, asks_fact=mid)]
        if case == "edit":
            rq += [R(case, "X", 3, h1 + [asst(marker(case, "X")), user(FOLLOW[2])],
                     [("anchor", "edit/X/t2", 2), ("kept_end", "edit/X/t1")])]
        if case == "regen":
            rq += [R(case, "X", "2r", h2, [("prompt_end", "regen/X/t2"), ("kept_end", "regen/X/t1")])]
        if case == "branch":
            rq += [R(case, "X", 3, h1 + [asst(marker(case, "X")), user(FOLLOW[2])],
                     [("anchor", "branch/X/t2", 2), ("kept_end", "branch/X/t1")]),
                   R(case, "X", 4, h2 + [asst(marker(case, "X")), user(FOLLOW[3])],
                     [("kept_end", "branch/X/t2"), ("anchor", "branch/X/t3", 2)])]
    # two chats with one system prompt
    shared = sys_msg(9, 4000)
    s1, u1 = [shared, passage("shared_system", "S", 31, 1500)], [shared, passage("shared_system", "U", 32, 1500)]
    rq += [R("shared_system", "S", 1, s1), R("shared_system", "U", 1, u1, [("anchor", "shared_system/S/t1", 1)]),
           R("shared_system", "S", 2, s1 + [asst(marker("shared_system", "S")), user(FACT_Q)],
             [("kept_end", "shared_system/S/t1")], asks_fact=True),
           R("shared_system", "U", 2, u1 + [asst(marker("shared_system", "U")), user(FACT_Q)],
             [("kept_end", "shared_system/U/t1")], asks_fact=True)]
    # one id for two chats
    p1, q1 = [sys_msg(10, 300), passage("same_id", "P", 41, 1800)], [sys_msg(11, 300), passage("same_id", "Q", 42, 1800)]
    one = "m87s2-same_id"
    rq += [R("same_id", "P", 1, p1, cid=one), R("same_id", "Q", 1, q1, cid=one),
           R("same_id", "P", 2, p1 + [asst(marker("same_id", "P")), user(FACT_Q)], [("kept_end", "same_id/P/t1")], cid=one,
             asks_fact=True),
           R("same_id", "Q", 2, q1 + [asst(marker("same_id", "Q")), user(FACT_Q)], [("kept_end", "same_id/Q/t1")], cid=one,
             asks_fact=True)]
    # images: thinking on (three turns), thinking off, a swap of equal size
    for case, chat, think, col, shp in (("image_think", "I", True, "red", "square"), ("image_nothink", "J", False, "blue", "circle")):
        m1 = [sys_msg(12, 200), user(MEDIA_Q, [f"{case}.png"])]
        m2 = m1 + [{"role": "assistant", "content": f"{col} {shp}"}, user(MEDIA_AGAIN)]
        ans = {"colour": col, "shape": shp}
        rq += [R(case, chat, 1, m1, think=think, answer=ans),
               R(case, chat, 2, m2, [("kept_end", f"{case}/{chat}/t1")], think=think, answer=ans)]
        if think:
            rq += [R(case, chat, 3, m2 + [{"role": "assistant", "content": f"{col} {shp}"}, user(MEDIA_AGAIN)],
                     [("kept_end", f"{case}/{chat}/t2")], think=think, answer=ans)]
    # the picture swapped in the HISTORY of the next turn (only so `old` shows its fault, with thinking off: K);
    # fixed answers name no colour or shape
    a, b = {"colour": "green", "shape": "square"}, {"colour": "yellow", "shape": "circle"}
    noted = {"role": "assistant", "content": "Noted."}
    for chat, s, think in (("K", 13, False), ("M", 17, True)):
        k2 = [sys_msg(s, 200), user(MEDIA_Q, ["swap_b.png"]), noted, user(MEDIA_AGAIN)]
        rq += [R("image_swap", chat, 1, [k2[0], user(MEDIA_Q, ["swap_a.png"])], think=think, answer=a),
               R("image_swap", chat, 2, k2, [("anchor", f"image_swap/{chat}/t1", 1)], think=think, answer=b,
                 old_answer=None if think else a)]
        if not think:
            rq += [R("image_swap", chat, 3, k2 + [noted, user(MEDIA_AGAIN)], [("kept_end", "image_swap/K/t2")],
                     think=think, answer=b)]
    # video: a second turn, then the clip swapped
    v1 = [sys_msg(14, 200), user(MEDIA_Q, ["clip_a.avi"])]
    rq += [R("video", "V", 1, v1, answer={"colour": "red", "shape": "square"}),
           R("video", "V", 2, v1 + [{"role": "assistant", "content": "red square"}, user(MEDIA_AGAIN)],
             [("kept_end", "video/V/t1")], answer={"colour": "red", "shape": "square"}),
           R("video", "V", 3, [v1[0], user(MEDIA_Q, ["clip_b.avi"])], [("anchor", "video/V/t1", 1)],
             answer={"colour": "blue", "shape": "square"})]
    # a cancel mid-stream and the chat's next turn
    c1 = [sys_msg(15, 300), passage("cancel", "C", 51, 2400)]
    rq += [R("cancel", "C", 1, c1, cancel=True),
           R("cancel", "C", 2, c1 + [asst(marker("cancel", "C")), user(FOLLOW[0])],
             [("prompt_end", "cancel/C/t1"), ("anchor", "cancel/C/t1", 1)])]
    # one text chat that crosses 65,536 tokens (the verify kernel's threshold)
    w1, w2 = cross_words or (0, 0)
    x1 = [sys_msg(16, 300), passage("crossing", "L", 61, w1 or 40000)]
    rq += [R("crossing", "L", 1, x1),
           R("crossing", "L", 2, x1 + [asst(marker("crossing", "L")), user("More text:\n\n" + filler(62, w2 or 6000)
                                                                             + "\n\n" + FOLLOW[0])],
             [("kept_end", "crossing/L/t1")])]
    return rq


CASE_KINDS = ("alt", "tool", "edit", "regen", "branch", "missing_id", "swap", "shared_system", "same_id", "image_think",
              "image_nothink", "image_swap", "video", "cancel", "crossing")
MEDIA = {"image_think.png": ("png", "red", "square"), "image_nothink.png": ("png", "blue", "circle"),
         "swap_a.png": ("png", "green", "square"), "swap_b.png": ("png", "yellow", "circle"),
         "clip_a.avi": ("avi", "red", "square"), "clip_b.avi": ("avi", "blue", "square")}


def media_bytes(name: str) -> bytes:
    kind, col, shp = MEDIA[name]
    return png(col, shp) if kind == "png" else avi(col, shp)


# ==================================================================================================================== freeze
def render_form(msgs: list, media_sha: dict) -> list:
    """The messages as rendered for positions: a carried reply as a fixed placeholder, each media item as a text marker
    holding its digest (so two pictures of equal size differ in the rendering, as they must in the worker's identity)."""
    out = []
    for m in msgs:
        if "carry" in m:
            out.append({"role": "assistant", "content": SENTINEL + "reply",
                        **({"tool_calls": [PLACEHOLDER_CALL]} if m.get("tool") else {})})
        elif "carry_call" in m:
            out.append({"role": "tool", "tool_call_id": PLACEHOLDER_CALL["id"], "content": m["content"]})
        elif isinstance(m.get("content"), list):
            out.append({"role": m["role"], "content": [
                {"type": "text", "text": f"<<media {media_sha[c['media']][:16]}>>"} if "media" in c else c
                for c in m["content"]]})
        else:
            out.append(m)
    return out


def variable(m: dict) -> bool:
    """Content whose token count only the served run knows: a carried reply, media. (A tool result's served call id is
    not rendered by the two models' templates: it counts as fixed.)"""
    return "carry" in m or isinstance(m.get("content"), list)


def boundary(render, msgs: list, i: int, tools, think) -> int:
    """The position in a rendering of `msgs` where message i begins (end of message i-1), from below: the common prefix
    with the rendering of msgs[:i] + a sentinel message of msgs[i]'s role (the header of message i included)."""
    full = render(msgs, tools, True, think)
    if i >= len(msgs):
        return len(full)
    return lcp(full, render(msgs[:i] + [{"role": msgs[i]["role"], "content": SENTINEL}], tools, False, think))


def msg_end(render, msgs: list, j: int, tools, think) -> int:
    """Where message j ends (the next one, or the generation prompt, begins)."""
    if j + 1 < len(msgs):
        return boundary(render, msgs, j + 1, tools, think)
    return lcp(render(msgs, tools, True, think), render(msgs, tools, False, think))


def at(render, req: dict, msgs: list, pos: int, what: str) -> dict:
    """A position of request `req` as the run can check it: `abs` (only fixed tokens before it) or `from_end` (only
    fixed tokens after it: the served prompt_tokens minus k)."""
    var = [i for i, m in enumerate(req["messages"]) if variable(m)]
    me = render(msgs, req["tools"], True, req["thinking"])
    if not var or pos <= boundary(render, msgs, var[0], req["tools"], req["thinking"]):
        return {"mode": "abs", "at": pos}
    if pos >= msg_end(render, msgs, var[-1], req["tools"], req["thinking"]):
        return {"mode": "from_end", "k": len(me) - pos}
    e = Refused(f"{req['rid']}: {what} {pos} has served content (media / a carried reply) on both sides: no position "
                f"can be written down before the run")
    e.pos = pos          # resolve() may drop it where a larger option covers it
    raise e


def resolve(req: dict, by: dict, render, media_sha: dict) -> dict:
    """Every usable boundary of the named sources, as positions; compare takes the largest. A kept end carries two: the
    kept end (the source's answer is, byte for byte, the assistant text this request carries, and no tool call) and
    the source's prompt end (the common prefix of the two renderings: `src_end`, the source's served prompt_tokens
    minus k). A position that cannot be written down is dropped only where another kept end's source prompt covers
    it (that option's start is then the larger one); else freeze refuses."""
    msgs = render_form(req["messages"], media_sha)
    me = render(msgs, req["tools"], True, req["thinking"])
    opts, unwritable, reads = [], [], False
    for cand in req["expect_from"]:
        try:
            o = option(req, cand, by, render, media_sha, msgs, me)
        except Refused as e:
            if not hasattr(e, "pos"):
                raise
            unwritable.append(e)
            continue
        if o is READS_MEDIA:
            reads = True
        elif o:
            opts.append(o)
    for e in unwritable:
        if not any(o.get("cover", -1) >= e.pos for o in opts):
            raise e
    for o in opts:
        o.pop("cover", None)
    lu = [i for i, m in enumerate(msgs) if m["role"] == "user"][-1]
    return {"options": opts, "reads_media": reads, "tokens": len(me), "text_only": not any(variable(m) for m in req["messages"]),
            "last_user": at(render, req, msgs, boundary(render, msgs, lu, req["tools"], req["thinking"]),
                            "the last user turn")}


READS_MEDIA = {"reads_media": True}      # the boundary exists, but the part after it holds a medium


def option(req: dict, cand: list, by: dict, render, media_sha: dict, msgs: list, me: list) -> dict | None:
    kind, src = cand[0], by[cand[1]]
    smsgs = render_form(src["messages"], media_sha)
    sids = render(smsgs, src["tools"], True, src["thinking"])
    o = {"source": src["rid"], "boundary": kind if kind != "anchor" else f"before user {cand[2]}"}

    def reads_media(i):         # scope 5: a part that is read holds no medium, else the request is read from the start
        return any(isinstance(m.get("content"), list) for m in req["messages"][i:])
    if kind == "prompt_end":
        p = lcp(me, sids)      # a regenerate: the whole earlier prompt; after a cancel: up to its re-tokenised tail
        if p < len(sids) - TOL:
            return None
        o["at"] = at(render, req, msgs, min(p, len(me) - 1), "the prompt end")
    elif kind == "kept_end":
        n = len(src["messages"])
        if [canon(m) for m in req["messages"][:n]] != [canon(m) for m in src["messages"]]:
            raise Refused(f"{req['rid']}: kept_end of {src['rid']} but its history is not that request's")
        p, svar = lcp(me, sids), [i for i, x in enumerate(src["messages"]) if variable(x)]
        if svar and msg_end(render, smsgs, svar[-1], src["tools"], src["thinking"]) > p:
            raise Refused(f"{req['rid']}: the prompt end of {src['rid']} has served content after it")
        if reads_media(n):
            return READS_MEDIA
        m = req["messages"][n]
        o.update(at=at(render, req, msgs, boundary(render, msgs, n + 1, req["tools"], req["thinking"]), "the kept end"),
                 carries=None if "carry" in m else m["content"],          # None: the arm's own answer, carried
                 prompt_end={"mode": "src_end", "src": src["rid"], "k": len(sids) - p}, cover=p)
    elif kind == "anchor":
        ui = [i for i, m in enumerate(smsgs) if m["role"] == "user"][int(cand[2]) - 1]
        pos = boundary(render, smsgs, ui, src["tools"], src["thinking"])
        if lcp(me, sids) < pos:
            return None
        if reads_media(ui):
            return READS_MEDIA
        o["at"] = at(render, req, msgs, pos, "the anchor")
    else:
        raise Refused(f"{req['rid']}: unknown boundary {kind!r}")
    return o


def pos_of(spec: dict, prompt, rows: dict):
    if spec["mode"] == "abs":
        return spec["at"]
    base = prompt if spec["mode"] == "from_end" else (rows.get(spec["src"]) or {}).get("prompt_tokens")
    return base - spec["k"] if isinstance(base, int) else None


def kept(o: dict, rows: dict) -> bool:
    rep = (rows.get(o["source"]) or {}).get("reply") or {}
    return not rep.get("tool_calls") and (o["carries"] is None or rep.get("content") == o["carries"])


def start_window(r: dict, rows: dict, prompt: int) -> tuple:
    """(lo, hi, option, spec) of request r's expected start on an arm whose rows are `rows` (rid -> row): the largest
    usable position, at most prompt_tokens - 1 (a request always reads at least one token), TOL below it."""
    best = (0, {"source": None, "boundary": "cold"}, {"mode": "abs", "at": 0})
    for o in r["expect"]["options"]:
        spec = o["at"] if o["boundary"] != "kept_end" or kept(o, rows) else o["prompt_end"]
        p = pos_of(spec, prompt, rows)
        if p is not None and p > best[0]:
            best = (p, o, spec)
    hi = max(0, min(best[0], prompt - 1))
    return max(0, hi - TOL), hi, best[1], best[2]


def cold_problems(rq: list, render, media_sha: dict) -> list:
    p, seen = [], {}
    for r in rq:
        me = render(render_form(r["messages"], media_sha), r["tools"], True, r["thinking"])
        if not r["expect"]["options"] and not r["swap_before"] and not r["expect"]["reads_media"]:
            m = max([lcp(me, o) for o in seen.get(r["case"], [])] or [0])
            if m > COLD_SLACK:
                p.append(f"{r['rid']}: expected cold but shares {m} tokens with an earlier request of its case")
        seen.setdefault(r["case"], []).append(me)
    return p


def body_of(req: dict, model: str, sampling: dict) -> dict:
    b = {"model": model, "messages": req["messages"], "max_tokens": MAX_TOKENS, "stream": bool(req["cancel"]),
         "seed": rowschema.sample_seed(req["rid"], 0, SEED_BASE), "enable_thinking": bool(req["thinking"]),
         **{k: sampling[k] for k in W.SAMPLING_KEYS if k in sampling}}
    if req["tools"]:
        b["tools"] = req["tools"]
    return b


def default_render(tok, entry: dict):
    tkw = S1.served_template_kwargs(entry)

    def render(msgs, tools, gen, think):
        kw = dict(tkw, enable_thinking=bool(think), reasoning=bool(think))
        return S1.templated_ids(tok, msgs, tools, kw, add_generation_prompt=gen)
    return render


def registry_model(registry: Path, model: str) -> tuple[dict, dict]:
    import yaml  # lazy
    doc = yaml.safe_load(Path(registry).read_text())
    for e in doc.get("models") or []:
        if isinstance(e, dict) and e.get("name") == model:
            return doc, e
    raise Refused(f"{portable(registry)} has no models entry {model}")


def deployed_sampling(registry: Path, model: str) -> dict:
    """Stage 3 (Sol 10): the sampling keys the registry deploys for the model (temperature and top_p at least); the
    keys it does not deploy are left out of the bodies, as the server's own defaults apply to them, and named in the
    schedule (`not_deployed_sampling`, see build_schedule)."""
    from bench.model_params import params_for  # lazy: yaml
    p = params_for(model, profile="deployed", registry_path=str(registry))
    missing = [k for k in ("temperature", "top_p") if p.get(k) is None]
    if missing:
        raise Refused(f"deployed generation_defaults of {model} lack {missing}")
    return {k: p[k] for k in W.SAMPLING_KEYS if p.get(k) is not None}


def size_crossing(render, media_sha) -> tuple:
    """Words for the crossing chat: turn 1 below CROSS_T1 tokens, turn 2 above CROSS_T2."""
    w1, w2 = 40000, 6000
    for _ in range(8):
        rq = {r["rid"]: r for r in build_cases((w1, w2)) if r["case"] == "crossing"}
        n1 = len(render(render_form(rq["crossing/L/t1"]["messages"], media_sha), None, True, True))
        n2 = len(render(render_form(rq["crossing/L/t2"]["messages"], media_sha), None, True, True))
        if CROSS_T1 - 4096 <= n1 <= CROSS_T1 and n2 >= CROSS_T2:
            return w1, w2
        w1 = max(1000, int(w1 * (CROSS_T1 - 2048) / max(n1, 1)))
        if n2 - n1 < CROSS_T2 - CROSS_T1 + 1024 or CROSS_T1 - 4096 <= n1 <= CROSS_T1:   # turn 1 fits: turn 2 is short
            w2 = int(w2 * 1.3) + 200
    raise Refused(f"crossing chat cannot be sized ({n1} / {n2} tokens; need <= {CROSS_T1} then >= {CROSS_T2})")


def build_schedule(model: str, render, sampling: dict, tokenizer_facts: dict) -> tuple[dict, dict]:
    text_only = model in TEXT_ONLY_MODELS
    files = {} if text_only else {n: media_bytes(n) for n in MEDIA}
    msha = {n: sha256_bytes(b) for n, b in files.items()}
    cw = size_crossing(render, msha)
    rq = build_cases(cw, True) if text_only else build_cases(cw)
    by = {r["rid"]: r for r in rq}
    if len(by) != len(rq) or [k for k in applicable_kinds(text_only) if k not in {r["kind"] for r in rq}]:
        raise Refused("case table: duplicate request ids or a missing case kind")
    for r in rq:
        r["expect"] = resolve(r, by, render, msha)
        r["body"] = body_of(r, model, sampling)
        r["body_sha256"] = sha256_bytes(canon(r["body"]))
    bad = cold_problems(rq, render, msha)
    if bad:
        raise Refused("; ".join(bad[:4]))
    doc = {"schema": SCHEMA_SCHEDULE, "model": model, "instrument": "bench.m87_s2_served", "tol": TOL,
           "cold_slack": COLD_SLACK, "gate_t": GATE_T, "max_tokens": MAX_TOKENS, "sampling": sampling, "min_read": 1,
           "tokenizer": tokenizer_facts, "media": {n: {"sha256": msha[n], "kind": MEDIA[n][0], "colour": MEDIA[n][1],
                                                       "shape": MEDIA[n][2], "bytes": len(files[n])} for n in files},
           "rule": "expected start = the largest of the options' positions (none: cold), at most prompt_tokens - "
                   "min_read (a request always reads at least one token); a window [position - tol, position]. A "
                   "kept_end option holds two positions: `at` when the arm's recorded answer of the source is, byte "
                   "for byte, `carries` (null: the arm's own answer, carried) and no tool call, else `prompt_end`. "
                   "Modes: `abs` a token position; `from_end` the served prompt_tokens - k (media or a carried reply "
                   "before it: the worker's own counts); `src_end` the source's served prompt_tokens - k",
           **({"not_applicable": not_applicable(model)} if text_only else {}),
           # stage 3 (Sol 10): only where the registry deploys fewer keys, so a full model's schedule sha is unchanged
           **({"not_deployed_sampling": [k for k in W.SAMPLING_KEYS if k not in sampling]}
              if any(k not in sampling for k in W.SAMPLING_KEYS) else {}),
           "requests": rq}
    return doc, files


def applicable_kinds(text_only: bool) -> list:
    return [k for k in CASE_KINDS if not (text_only and k in MEDIA_KINDS)]


def not_applicable(model: str) -> dict:
    """Stage 3: what does not apply to a text-only model, written into its schedule before the run."""
    return {"why": f"{model} reads text only", "kinds": list(MEDIA_KINDS), "controls": list(TEXT_ONLY_CONTROLS),
            "witness_ways": list(TEXT_ONLY_WITNESS_WAYS)}


def table_markdown(doc: dict) -> str:
    lines = [f"# M87 stage 2 parity schedule: {doc['model']}", "",
             f"Expected start of every `apc` request (tolerance {doc['tol']} tokens below the position).", "",
             "| request | kind | chat id | options (the largest applies) | tokens |", "|---|---|---|---|---|"]

    def show(s):
        return s["at"] if s["mode"] == "abs" else f"served - {s['k']}" if s["mode"] == "from_end" else \
            f"{s['src']} served - {s['k']}"
    for r in doc["requests"]:
        e = r["expect"]
        opts = "; ".join(f"{o['boundary']} of {o['source']}: {show(o['at'])}"
                         + (f" (answer differs / tool call: {show(o['prompt_end'])})" if "prompt_end" in o else "")
                         for o in e["options"]) or "cold: 0"
        lines.append(f"| {r['rid']} | {r['kind']} | {r['chat_id'] or '(none)'} | {opts} | {e['tokens']} |")
    return "\n".join(lines) + "\n"


def cmd_freeze(a, render=None, sampling=None) -> int:
    out = Path(a.out)
    try:
        if a.model not in MODELS:
            raise Refused(f"--model {a.model!r} is not one of {MODELS}")
        for p in (out, Path(str(out) + ".table.md"), Path(str(out) + ".media")):
            if p.exists():
                raise Refused(f"{p} exists (a frozen schedule is never overwritten)")
        facts = {"name": a.model}
        if render is None:
            reg = Path(a.registry or paths.repo_root() / W.REGISTRY)
            _, entry = registry_model(reg, a.model)
            vision = "vision" in ((entry.get("presentation") or {}).get("capabilities") or [])
            if vision == (a.model in TEXT_ONLY_MODELS):       # stage 3: the schedule's media follow the registry
                raise Refused(f"{a.model}: registry capabilities {'carry' if vision else 'lack'} vision, the instrument "
                              f"freezes it {'text-only' if vision else 'with media'}: they must agree")
            tok = s34.load_tokenizer(entry["hf_path"], getattr(a, "tokenizer_factory", None))
            facts = s34.tokenizer_facts(tok, entry["hf_path"])
            facts.pop("name_or_path", None)
            render, sampling = default_render(tok, entry), deployed_sampling(reg, a.model)
        doc, files = build_schedule(a.model, render, sampling, facts)
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    mdir = Path(str(out) + ".media")
    mdir.mkdir(parents=True)
    for n, b in files.items():
        (mdir / n).write_bytes(b)
    W.write_new(out, doc)
    Path(str(out) + ".table.md").write_text(table_markdown(doc))
    print(json.dumps({"out": str(out), "requests": len(doc["requests"])}))
    return EXIT_PASS


def load_schedule(path) -> tuple[dict, str]:
    doc, sha = W.load_json_sha(path)
    if doc.get("schema") != SCHEMA_SCHEDULE:
        raise Refused(f"{path}: not a {SCHEMA_SCHEDULE} schedule")
    mdir = Path(str(path) + ".media")
    for n, m in doc["media"].items():
        if not (mdir / n).is_file() or sha256_file(mdir / n) != m["sha256"]:
            raise Refused(f"media {n} missing or not its frozen bytes")
    for r in doc["requests"]:
        if sha256_bytes(canon(r["body"])) != r["body_sha256"]:
            raise Refused(f"{r['rid']}: body does not hash to body_sha256")
    return doc, sha


# =========================================================================================================== bodies on the wire
def media_item(name: str, mdir: Path) -> dict:
    if name.endswith(".png"):
        return {"type": "image_url", "image_url": {"url": "data:image/png;base64,"
                                                   + base64.b64encode((mdir / name).read_bytes()).decode()}}
    return {"type": "video_url", "video_url": {"url": str(mdir / name)}}


def fill(body: dict, replies: dict) -> dict:
    """The body as this arm sends it (media still named): carried replies are the arm's own served ones."""
    msgs = []
    for m in body["messages"]:
        if "carry" in m:
            rep = replies[m["carry"]]
            msgs.append({"role": "assistant", "content": rep.get("content") or "",
                         **({"tool_calls": rep["tool_calls"]} if rep.get("tool_calls") else {})})
        elif "carry_call" in m:          # only after a real call (no_call() is checked first): never an invented one
            msgs.append({"role": "tool", "tool_call_id": replies[m["carry_call"]]["tool_calls"][0].get("id"),
                         "content": m["content"]})
        else:
            msgs.append(m)
    return {**body, "messages": msgs}


def no_call(body: dict, replies: dict) -> str | None:
    """The source of a tool result whose turn made no call (None: every carried result has its call)."""
    return next((m["carry_call"] for m in body["messages"] if "carry_call" in m
                 and not (replies.get(m["carry_call"]) or {}).get("tool_calls")), None)


def input_sha(body: dict) -> str:
    """The body's hash with the server-made tool-call ids normalised (the two models' templates do not render them):
    equal model inputs hash equal across arms. The wire hash (`sent_sha256`) is kept beside it."""
    msgs = []
    for m in body["messages"]:
        m = {k: v for k, v in m.items() if k != "tool_call_id"}
        if m.get("tool_calls"):
            m["tool_calls"] = [{"type": c.get("type"), "function": c.get("function")} for c in m["tool_calls"]]
        msgs.append(m)
    return sha256_bytes(canon({**body, "messages": msgs}))


def wire(body: dict, mdir: Path) -> dict:
    msgs = [{**m, "content": [media_item(c["media"], mdir) if "media" in c else c for c in m["content"]]}
            if isinstance(m.get("content"), list) else m for m in body["messages"]]
    return {**body, "messages": msgs}


# ===================================================================================================================== live
class Live(S1.M87Live):
    """Stage 1's `M87Live` (W4's `Live` beneath, unchanged) plus `/v1/completions`."""

    def completions(self, body: dict, timeout: float) -> dict:
        t0 = time.perf_counter()
        resp = s34.post_raw("/v1/completions", body, {}, timeout)
        try:
            r = json.loads(resp.read())
        except (ValueError, OSError) as e:
            raise Transport(f"/v1/completions: malformed response: {type(e).__name__}") from e
        finally:
            resp.close()
        ch = (r.get("choices") or [{}])[0]
        u = r.get("usage") or {}
        return {"response_id": r.get("id"), "content": ch.get("text") or "", "finish_reason": ch.get("finish_reason"),
                "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
                "cached_tokens": cached_of(u), "usage": u, "wall_s": round(time.perf_counter() - t0, 3)}


def cached_of(usage: dict):
    v = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    return v if isinstance(v, int) else usage.get("cached_tokens")


def arm_env(arm: str, a) -> dict:
    if arm in APC_ARMS:
        return {**APC_ENV, **({"PYTHONPATH": str(WITNESS_HOOK)} if getattr(a, "witness", False) else {})}
    return {"MLX_VLM_CACHE_SESSION_MAX": str(a.session_max)}


def witness_facts() -> dict:
    """The witness as this run loads it; the hook directory must hold the hook alone (PYTHONPATH shadows nothing)."""
    extra = sorted(p.name for p in WITNESS_HOOK.iterdir() if p.name not in ("sitecustomize.py", "__pycache__"))
    if extra:
        raise Refused(f"{portable(WITNESS_HOOK)} holds more than the hook: {extra}")
    return {"hook": portable(WITNESS_HOOK), "hook_sha256": sha256_file(WITNESS_HOOK / "sitecustomize.py"),
            "module": portable(WITNESS_FILE), "module_sha256": sha256_file(WITNESS_FILE)}


def env_problems(who: str, env: dict, arm: str, a) -> list:
    if env is None:
        return [f"{who} environment unreadable"]
    p = []
    want_max = "1" if arm in APC_ARMS else str(a.session_max)
    if env.get("MLX_VLM_CACHE_SESSION_MAX") != want_max:
        p.append(f"{who} MLX_VLM_CACHE_SESSION_MAX={env.get('MLX_VLM_CACHE_SESSION_MAX')!r} (arm {arm} needs {want_max})")
    want_apc = APC_ENV if arm in APC_ARMS else {}
    got_apc = {k: env.get(k) for k in s34.apc_vars(env)}
    if got_apc != want_apc:
        p.append(f"{who} APC variables {sorted(got_apc)} != {sorted(want_apc)} (arm {arm})")
    if getattr(a, "witness", False):          # Part S: exactly the hook directory, nothing else
        if os.path.realpath(env.get("PYTHONPATH") or "/nonexistent") != os.path.realpath(WITNESS_HOOK):
            p.append(f"{who} PYTHONPATH is not exactly the witness hook directory (--witness)")
    elif "PYTHONPATH" in env:
        p.append(f"{who} environment carries PYTHONPATH")
    if any(k.startswith(("CLAUDE", "ANTHROPIC_")) for k in env):
        p.append(f"{who} environment carries agent-session variables (not launched through clean_agent_env.sh)")
    return p


def worker_problems(w: dict, entry: dict, arm: str, a, health: dict, metrics: dict) -> list:
    flag = s34._prov()._flag_value
    argv = w.get("argv") or []
    p = env_problems("worker", w.get("env"), arm, a)
    if flag(argv, "--model") != entry.get("hf_path"):
        p.append(f"worker --model {flag(argv, '--model')!r} != registry hf_path {entry.get('hf_path')!r}")
    on = isinstance(health, dict) and health.get("apc_enabled") is True
    serial = S1.apc_block_of(metrics).get("serial")
    if arm in APC_ARMS:
        if not on or not isinstance(serial, dict):
            return p + ["worker reports no serial APC pool (apc_enabled / apc.serial)"]
        if serial.get("max_hot") != a.apc_max_hot:
            p.append(f"serial max_hot {serial.get('max_hot')!r} != {a.apc_max_hot}")
        if serial.get("memory_limit_bytes") != int(a.apc_memory_limit_gb * (1 << 30)):
            p.append(f"serial memory_limit_bytes {serial.get('memory_limit_bytes')!r} != {a.apc_memory_limit_gb} GiB")
        for f, v in zip(APC_FLAGS, (a.apc_max_hot, a.apc_memory_limit_gb)):
            got = flag(argv, f)
            if got is not None and float(got) != float(v):
                p.append(f"worker {f} {got!r} != {v}")
    elif on or serial is not None:
        p.append(f"arm {arm} worker reports APC on (the legacy cache serves this arm)")
    return p


def entry_problems(entry: dict, arm: str, a) -> list:
    keys = {"apc_max_hot": entry.get("apc_max_hot"), "apc_memory_limit_gb": entry.get("apc_memory_limit_gb")}
    if arm in APC_ARMS:
        want = {"apc_max_hot": a.apc_max_hot, "apc_memory_limit_gb": a.apc_memory_limit_gb}
        return [] if keys == want else [f"registry {entry.get('name')} APC keys {keys} != {want}"]
    return [f"registry {entry.get('name')} carries {k} (arm {arm} serves the legacy cache)" for k, v in keys.items()
            if v is not None]


def pin_problems(pins: dict, vlm: str, serve: str) -> list:
    p = []
    for sub, want in (("src/mlx-vlm", vlm), ("src/mlx-serve", serve)):
        got = pins["submodules"][sub]["gitlink"]
        if not want or not got.startswith(want):
            p.append(f"{sub} gitlink {got[:12]} is not the pin {want!r}")
    return p


def worker_log(router_env: dict, override, model: str) -> Path:
    if override:
        return Path(override).resolve()
    env = router_env or {}
    d = env.get("SABLE_MODEL_LOG_DIR") or os.path.join(env.get("TMPDIR") or "/tmp", "mlx-manager-logs")
    return Path(d) / f"{model}.log"


def preflight(a, *, capacity: bool = False) -> dict:
    arm = "apc" if capacity else a.arm
    if arm not in ARMS:
        raise Refused(f"--arm {arm!r}")
    if not capacity and a.model not in MODELS:
        raise Refused(f"--model {a.model!r} is not one of {MODELS}")
    model = CAP_MODEL if capacity else a.model
    for k, v in DEFAULT_PINS.get(arm, {}).items():
        if getattr(a, f"{k}_pin") is None:
            setattr(a, f"{k}_pin", v)
    if arm in APC_ARMS and (a.apc_max_hot is None or a.apc_memory_limit_gb is None):
        raise Refused("an APC arm needs --apc-max-hot and --apc-memory-limit-gb (recorded, checked against the worker)")
    if getattr(a, "witness", False) and (capacity or arm != "apc"):
        raise Refused("--witness is Part S: arm apc of `run` only")
    out = Path(a.out)
    for p in (out, aborted_path(out)):
        if p.exists():
            raise Refused(f"{p} exists (a record is never overwritten; an aborted arm runs again from the start)")
    wt = Path(a.arm_worktree).resolve()
    registry = wt / W.REGISTRY
    pins = s34.arm_pins(wt)
    bad = pin_problems(pins, a.vlm_pin, a.serve_pin)
    doc, entry = registry_model(registry, model)
    bad += entry_problems(entry, arm, a)
    for script in ("clean_agent_env.sh", "stack_stop.sh"):
        if not (wt / "scripts" / script).is_file():
            bad.append(f"arm worktree lacks scripts/{script}")
    if bad:
        raise Refused("; ".join(bad))
    return {"arm": arm, "model": model, "out": out, "wt": wt, "registry": registry, "doc": doc, "entry": entry,
            "pins": pins, "registry_sha256": sha256_file(registry)}


def arm_args(arm: str, a) -> dict:
    return {"arm": arm, "vlm_pin": a.vlm_pin, "serve_pin": a.serve_pin,
            "session_max": None if arm in APC_ARMS else a.session_max,
            "apc_max_hot": a.apc_max_hot if arm in APC_ARMS else None,
            "apc_memory_limit_gb": a.apc_memory_limit_gb if arm in APC_ARMS else None,
            "apc_env": {k: v for k, v in arm_env(arm, a).items() if k != "PYTHONPATH"},
            "witness": bool(getattr(a, "witness", False))}


def own(pre: dict, live, rec: dict, a, ready_timeout: float) -> dict:
    """Launch -> listener -> M50 -> router facts -> readiness (no HTTP request before ownership is verified)."""
    rec["launch"] = live.launch()
    if not live.router_listening(ready_timeout):
        raise Abort(f"no listener on :{W.ROUTER_PORT} from this launch within {ready_timeout} s")
    blk = live.m50()
    if blk.get("config_sha256") != pre["registry_sha256"]:
        raise Abort("M50: served config sha256 differs from the arm registry")
    owner = live.router_owner()
    bad = env_problems("router", owner.get("env"), pre["arm"], a)
    if not live.descends(owner.get("pid")):
        bad.append(f"router pid {owner.get('pid')} is not the process this run launched")
    if os.path.realpath(owner.get("cwd") or "") != os.path.realpath(pre["wt"]):
        bad.append("router cwd is not the arm worktree")
    if bad:
        raise Abort("; ".join(bad))
    if not live.router_ready(ready_timeout):
        raise Abort(f"router /health not 200 within {ready_timeout} s")
    rec["router"] = {"pid": blk.get("pid"), "config_sha256": blk.get("config_sha256"), "entry": scrub(blk)}
    return {"blk": blk, "env": owner.get("env") or {}}


def load(live, pre: dict, a, timeout: float, model: str | None = None) -> dict:
    model = model or pre["model"]
    live.post("/v1/models/load", {"model": model, "keep_alive": "240m"}, timeout)
    w = live.worker_facts()
    if model != pre["model"]:
        return {"pid": w.get("pid"), "model": model}
    bad = worker_problems(w, pre["entry"], pre["arm"], a, live.worker_health(), live.worker_metrics())
    if bad:
        raise Abort("; ".join(bad))
    pre["worker"] = {"pid": w["pid"], "argv": scrub(w.get("argv")), "model": model}
    return pre["worker"]


def recheck(live, pre: dict, a, o: dict, worker: dict) -> None:
    """At the end, as before the first request: M50, the same worker (argv, environment, APC facts), the arm unchanged."""
    live.m50(o["blk"])
    w = live.worker_facts()
    bad = worker_problems(w, pre["entry"], pre["arm"], a, live.worker_health(), live.worker_metrics())
    if w.get("pid") != worker.get("pid"):
        bad.append(f"worker pid {w.get('pid')} is not the one checked before ({worker.get('pid')})")
    if s34.arm_pins(pre["wt"]) != pre["pins"]:
        bad.append("the arm worktree changed during the run")
    if bad:
        raise Abort("exit check: " + "; ".join(bad))


def stop(live, rec: dict, launched: bool, owned: bool, rc: int) -> int:
    if not launched:
        return rc
    try:
        rec["stop"] = live.stop() if owned else live.stop_launch()
    except Exception as e:  # noqa: BLE001
        rec["stop"] = {"error": f"{type(e).__name__}: {e}", "launch_pids_alive": None, "router_port_free": False}
    st = rec["stop"]
    if st.get("launch_pids_alive") != [] or (owned and not st.get("router_port_free")):
        rec.setdefault("abort", f"stop did not free :{W.ROUTER_PORT} / this launch's processes")
        return EXIT_ABORT
    return rc


def identity(res: dict) -> dict:
    sh = res["raw_sha256"]
    return {"reasoning_sha256": sh["reasoning"], "content_sha256": sh["content"], "tool_calls_sha256": sh["tool_calls"],
            "finish_reason": res.get("finish_reason"), "completion_tokens": res.get("completion_tokens")}


def log_text(live, wlog: Path, off0, rid: str, wait_route: bool) -> str:
    """The worker log after the request (a missing or empty log is a harness fault, never an empty observation); on
    an apc arm, waits up to ROUTE_WAIT_S for the request's route line, then faults."""
    deadline = time.monotonic() + (ROUTE_WAIT_S if wait_route else 0)
    while True:
        try:
            end = live.log_size(wlog)
            if not end or off0 is None:
                raise fault(f"{rid}: worker log {wlog.name} missing or empty")
            text = live.log_window(wlog, off0, end)
        except (OSError, Transport, ValueError) as e:     # reading telemetry after the answer: a harness fault
            raise fault(f"{rid}: worker log unreadable: {e}") from e
        if not wait_route or any(x["request_id"] == rid for x in S1.parse_routes(text)):
            return text
        if time.monotonic() >= deadline:
            raise fault(f"{rid}: no route line in the worker log within {ROUTE_WAIT_S} s")
        live.sleep(0.5)


def witness_entries(text: str, rid, module_sha: str) -> list:
    """Part S: the witness's lines of request `rid` in its log window. No `select` entry (the witness did not load or
    did not see the request), an entry of another witness file, or a fault inside the witness: a harness fault."""
    out = []
    for line in text.splitlines():
        m = WITNESS_RE.search(line)
        if m:
            try:
                e = json.loads(m.group(1))
            except ValueError as err:
                raise fault(f"{rid}: unreadable witness line: {err}") from err
            if e.get("request") == rid:
                out.append(e)
    bad = [e for e in out if e.get("event") == "fault" or e.get("witness_sha256") != module_sha]
    if bad or not any(e.get("event") == "select" for e in out):
        raise fault(f"{rid}: witness " + (f"fault {bad[0].get('fault') or 'of another witness file'}" if bad
                                          else "reported no select (not loaded?)"))
    return out


def serve(live, req: dict, body: dict, mdir: Path, timeout: float, wlog: Path, apc: bool, witness=None) -> dict:
    """One request: sent, bracketed by the worker log; its row (a transport fault propagates: the run aborts).
    `witness`: the module sha of a Part S run (its entries join the row)."""
    hdr = {SESSION_HEADER: req["chat_id"]} if req["chat_id"] else {}
    off0 = live.log_size(wlog)
    sent = wire(body, mdir)
    row = {"rid": req["rid"], "case": req["case"], "kind": req["kind"], "sent_sha256": sha256_bytes(canon(body)),
           "input_sha256": input_sha(body), "frozen_sha256": req["body_sha256"]}
    if req["cancel"]:
        c = live.chat_cancel(req["rid"], hdr, {**sent, "stream": True}, CANCEL_AFTER_CHUNKS, timeout)
        row.update(cancel={k: c.get(k) for k in ("chunks_received", "closed_at_cut", "ended", "response_id")},
                   prompt_tokens=None, cached_tokens=None, reply={"content": "", "tool_calls": []})
        deadline = time.monotonic() + CANCEL_SETTLE_S
        while S1.summary_of(live.worker_metrics()).get("in_flight") != 0:
            if time.monotonic() >= deadline:
                raise fault(f"{req['rid']}: the cancelled request is still in flight after {CANCEL_SETTLE_S} s")
            live.sleep(2)
        rid = c.get("response_id")
        if (apc or witness) and rid:
            text = log_text(live, wlog, off0, rid, apc)
            if apc:                             # its start, for Part S to compare (the partial answer is not)
                row["routes"] = [x for x in S1.parse_routes(text) if x["request_id"] == rid]
            if witness:
                row["witness"] = witness_entries(text, rid, witness)
        return row
    res = live.chat(req["rid"], hdr, sent, timeout)
    bad = s34.answer_problems(res)
    if bad or not isinstance(res.get("prompt_tokens"), int):
        raise Abort(f"{req['rid']}: malformed response: {bad or 'no prompt_tokens'}")
    cached = cached_of(res.get("usage") or {}) if res.get("cached_tokens") is None else res["cached_tokens"]
    if not isinstance(cached, int):
        raise Abort(f"{req['rid']}: usage lacks cached_tokens")
    rid = res.get("response_id")
    text = log_text(live, wlog, off0, rid, apc)
    cuts = [int(m.group(3)) for m in map(S1.STORE_RE.search, text.splitlines())
            if m and m.group(1) == rid and m.group(2) == "1" and m.group(5) == "prefill"]
    row.update(prompt_tokens=res["prompt_tokens"], cached_tokens=cached, identity=identity(res),
               reply={"content": res.get("content") or "", "reasoning": res.get("reasoning") or "",
                      "tool_calls": res.get("tool_calls") or []},
               timings={k: (res.get("timings") or {}).get(k) for k in ("prompt_n", "cache_n", "predicted_n")},
               routes=[x for x in S1.parse_routes(text) if x["request_id"] == rid], cuts=sorted(cuts),
               memory=S1.parse_memory(text).get(rid), response_id=rid, wall_s=res.get("wall_s"))
    if witness:
        row["witness"] = witness_entries(text, rid, witness)
    return row


def run_case(live, case: list, rec: dict, pre: dict, a, mdir: Path, timeout: float, wlog: Path, watch, save) -> list:
    rows, replies = [], {}
    live.cache_reset()
    for req in case:
        if req["swap_before"]:
            other = a.swap_model or next(m for m in MODELS if m != pre["model"])
            rec["swaps"].append({"before": req["rid"], "away": load(live, pre, a, timeout, other),
                                 "back": load(live, pre, a, timeout)})
        if pre["arm"] == "apc-cold":
            live.cache_reset()
        src = no_call(req["body"], replies)
        if src or any(x.get("skipped") for x in rows):    # no invented call: the rest of the case is not sent
            row = {"rid": req["rid"], "case": req["case"], "kind": req["kind"], "frozen_sha256": req["body_sha256"],
                   "skipped": f"{src or 'an earlier request'} made no tool call", "reply": {}}
            rows.append(row)
            rec["rows"].append(row)
            save()
            continue
        body = fill(req["body"], replies)
        row = serve(live, req, body, mdir, timeout, wlog, pre["arm"] in APC_ARMS,
                    (pre.get("witness") or {}).get("module_sha256"))
        replies[req["rid"]] = row["reply"]
        rows.append(row)
        rec["rows"].append(row)
        save()
        if watch is not None:
            watch.rows.append({"finish_reason": (row.get("identity") or {}).get("finish_reason"),
                               "completion_tokens": (row.get("identity") or {}).get("completion_tokens")})
        lo, hi, o, _ = start_window(req, {x["rid"]: x for x in rows}, row["prompt_tokens"] or 1)
        say(f"{pre['arm']} {req['rid']}: prompt {row['prompt_tokens']} cached {row['cached_tokens']} "
            f"expected [{lo}, {hi}] ({o['boundary']} of {o['source']})")
    return rows


def cases_of(sdoc: dict) -> list:
    out = []
    for r in sdoc["requests"]:
        if not out or out[-1][0]["case"] != r["case"]:
            out.append([])
        out[-1].append(r)
    return out


def cmd_run(a, live_factory=None) -> int:
    try:
        pre = preflight(a)
        sdoc, ssha = load_schedule(a.schedule)
        if sdoc["model"] != pre["model"]:
            raise Refused(f"the schedule was frozen for {sdoc['model']}, not {pre['model']}")
        names = [c for c in (getattr(a, "cases", None) or "").split(",") if c]
        unknown = sorted(set(names) - {c[0]["case"] for c in cases_of(sdoc)})
        if unknown:
            raise Refused(f"--cases names no case of the schedule: {unknown}")
        if getattr(a, "witness", False):
            pre["witness"] = witness_facts()
        live = (live_factory or Live)(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log",
                                      arm_env(pre["arm"], a))
        if live.ports_busy():
            raise Refused(f"ports busy before launch: {live.ports_busy()} (stop the stack: scripts/stack_stop.sh)")
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    out, arm = pre["out"], pre["arm"]
    rec = {"schema": SCHEMA_ARM, "arm": arm, "model": pre["model"], "schedule_sha256": ssha,
           "registry_sha256": pre["registry_sha256"], "instrument_sha256": SCRIPT_SHA256, "args": arm_args(arm, a),
           "pins": pre["pins"], "worktree": portable(pre["wt"]), "rows": [], "swaps": [], "processes": [],
           "discarded": [], "status": "running"}
    todo = [c for c in cases_of(sdoc) if not names or c[0]["case"] in names]
    if names:
        rec["cases"] = names
    if pre.get("witness"):
        rec["witness"] = pre["witness"]

    def save():
        s34.atomic_write(out, scrub(rec))
    mdir = Path(str(a.schedule) + ".media").resolve()
    watch = s34.Watch(sum(len(c) for c in todo), f"m87s2/{arm}")
    proc = {"started": s34.now(), "power_start": live.power()}
    rec["processes"].append(proc)

    def body(wlog):
        for case in todo:
            for attempt in (1, 2):
                n0 = len(rec["rows"])
                try:
                    run_case(live, case, rec, pre, a, mdir, a.timeout, wlog, watch, save)
                    break
                except S1.InstrumentFault as e:   # a harness fault reruns that one case, never the leg
                    rec["discarded"] += rec["rows"][n0:]
                    del rec["rows"][n0:]
                    if attempt == 2:
                        raise Abort(f"harness fault twice on case {case[0]['case']}: {e}") from e
    rc = session(live, pre, a, rec, proc, watch, body)
    rec["status"] = "aborted" if rc != EXIT_PASS else "smoke" if names else "complete"
    if rc != EXIT_PASS:
        W.write_new(aborted_path(out), scrub(rec))
    save()
    return rc


def session(live, pre: dict, a, rec: dict, proc: dict, watch, body) -> int:
    """Launch -> ownership -> load -> body(worker log) -> the exit check. Any fault after launch aborts (EXIT_ABORT),
    never a verdict; what this run launched is always stopped."""
    launched = owned = False
    rc = EXIT_PASS
    try:
        launched = True
        o = own(pre, live, proc, a, a.ready_timeout)
        owned = True
        wlog = worker_log(o["env"], a.worker_log, pre["model"])
        proc["worker"] = load(live, pre, a, a.timeout)
        watch.start()
        body(wlog)
        recheck(live, pre, a, o, pre["worker"])
    except Exception as e:  # noqa: BLE001
        watch.errors += 1
        rec["abort"], rc = f"{type(e).__name__}: {e}", EXIT_ABORT
        say(f"ABORT {pre['arm']}: {e}")
    finally:
        watch.stop.set()
        rc = stop(live, proc, launched, owned, rc)
        proc["power_end"], proc["finished"] = live.power(), s34.now()
    return rc


def aborted_path(out: Path) -> Path:
    return Path(str(out) + ".aborted.json")


# ================================================================================================================== compare
def words(text: str) -> set:
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def media_grade(content: str, answer: dict) -> tuple:
    """('pass', []) names the right colour and shape and no other; ('fail', wrong) names a wrong one instead of a right
    one; ('void', wrong) anything else (both, neither, no content): unscorable."""
    w, wrong, instead, right = words(content), [], False, True
    for key, palette in (("colour", set(COLOURS) | OTHER["colour"]), ("shape", set(SHAPES) | OTHER["shape"])):
        bad = sorted((w & palette) - {answer[key]})
        wrong += bad
        instead |= bool(bad) and answer[key] not in w
        right &= answer[key] in w
    return ("fail" if instead else "pass" if right and not wrong else "void"), wrong


def foreign_codes(content: str, own_case: str, own_chat: str, all_chats: set) -> list:
    """Another chat's marker or planted code in an answer."""
    return sorted(c for k, h in all_chats if (k, h) != (own_case, own_chat) for c in (marker(k, h), fact(k, h))
                  if c in (content or ""))


def extra_cuts(r: dict, row: dict) -> list:
    """The row's prefill cuts other than the two both routes make: before the last user turn, and the prompt end
    (each within TOL)."""
    p = row.get("prompt_tokens")
    known = [k for k in (pos_of(r["expect"]["last_user"], p, {}), p) if isinstance(k, int)]
    return [c for c in row.get("cuts") or [] if not any(abs(c - k) <= TOL for k in known)]


def partition(case_rows: list, upto: str) -> list:
    sig = []
    for x in case_rows:
        sig.append((x["rid"], x.get("input_sha256"), x.get("cached_tokens"), x.get("prompt_tokens")))
        if x["rid"] == upto:
            break
    return sig


def first_diff(a: dict, b: dict) -> int | None:
    ta = (a.get("reasoning") or "") + SEP + (a.get("content") or "") + SEP + json.dumps(a.get("tool_calls") or [])
    tb = (b.get("reasoning") or "") + SEP + (b.get("content") or "") + SEP + json.dumps(b.get("tool_calls") or [])
    return None if ta == tb else s34.first_diff(ta, tb)


def strip_ids(calls: list) -> list:
    return [{"name": (c.get("function") or {}).get("name"), "arguments": (c.get("function") or {}).get("arguments")}
            for c in calls or []]


TOOL_ASKED = {"name": "get_weather", "arguments": {"city": "Paris"}}     # what TOOL_USER asks for


def asks_tool(r: dict) -> bool:
    """The request whose user turn asks for the call (the tool case's first turn)."""
    return r["kind"] == "tool" and r["turn"] == "1"


def called_as_asked(reply: dict) -> bool:
    for c in strip_ids((reply or {}).get("tool_calls")):
        try:
            args = json.loads(c["arguments"]) if isinstance(c["arguments"], str) else c["arguments"]
        except ValueError:
            continue
        if c["name"] == TOOL_ASKED["name"] and isinstance(args, dict) and \
                TOOL_ASKED["arguments"]["city"].lower() in str(args.get("city", "")).lower():    # "Paris, France" too
            return True
    return False


def record_problems(rec: dict, arm: str, sdoc: dict, ssha: str, witnessed: bool = False) -> list:
    p = []
    if rec.get("schema") != SCHEMA_ARM or rec.get("arm") != arm:
        p.append(f"{arm}: not a {SCHEMA_ARM} record of arm {arm}")
    if bool((rec.get("args") or {}).get("witness") or rec.get("witness")) != witnessed:
        p.append(f"{arm}: a witnessed record (Part S) is never an arm of Part P" if not witnessed
                 else f"{arm}: not a witnessed record (run --witness)")
    want = [r["rid"] for r in sdoc["requests"]]
    if arm == "old" and rec.get("status") == "smoke" and rec.get("cases") == ["image_swap"]:
        want = [r["rid"] for r in sdoc["requests"] if r["case"] == "image_swap"]      # the known positive only
    elif rec.get("status") != "complete":
        p.append(f"{arm}: record status {rec.get('status')!r} (a smoke or an aborted run is never graded)")
    if rec.get("schedule_sha256") != ssha or rec.get("model") != sdoc["model"]:
        p.append(f"{arm}: recorded on another schedule / model")
    rids = [x["rid"] for x in rec.get("rows") or []]
    if sorted(rids) != sorted(want):
        p.append(f"{arm}: rows {len(rids)} do not cover the schedule's {len(want)} requests once each")
    for x in rec.get("rows") or []:
        if x.get("frozen_sha256") not in {r["body_sha256"] for r in sdoc["requests"] if r["rid"] == x["rid"]}:
            p.append(f"{arm} {x['rid']}: not bound to its frozen body")
    return p


def compare(recs: dict, sdoc: dict, ssha: str) -> dict:
    by = {arm: {x["rid"]: x for x in rec["rows"]} for arm, rec in recs.items()}
    L, A, C, O = by["legacy"], by["apc"], by.get("apc-cold"), by.get("old")
    chats = {(r["case"], r["chat"]) for r in sdoc["requests"]}
    table, fails, voids = [], [], []
    compared, warm, reuse = {k: 0 for k in CASE_KINDS}, {k: 0 for k in CASE_KINDS}, {"compared": 0, "listed": 0}
    case_rows, case_cuts = {"legacy": {}, "apc": {}}, {}
    cancelled, forgot = {r["rid"] for r in sdoc["requests"] if r["cancel"]}, set()
    for arm, rows in case_rows.items():
        for r in sdoc["requests"]:
            rows.setdefault(r["case"], []).append(by[arm][r["rid"]])

    def out(kind, msg, res, line):
        (fails if kind == "FAIL" else voids).append(msg)
        line["results"].append(res)
    for r in sdoc["requests"]:
        rid, lr, ar = r["rid"], L[r["rid"]], A[r["rid"]]
        line = {"rid": rid, "kind": r["kind"], "results": []}
        table.append(line)
        skipped = [arm for arm in APC_ARMS + ("legacy",) if (by.get(arm) or {}).get(rid, {}).get("skipped")]
        if skipped:
            out("VOID", f"{rid}: not sent on {skipped} ({by[skipped[0]][rid]['skipped']}): kind {r['kind']} is not "
                        f"measured", "skipped", line)
            line["class"] = "skipped"
            continue
        if r["cancel"]:
            bad = [a for a in ("legacy",) + APC_ARMS if a in by and   # a true mid-stream close, never an early end
                   [by[a][rid]["cancel"].get(k) for k in ("closed_at_cut", "ended")] != [True, "cut"]]
            if bad:
                out("VOID", f"{rid}: the stream was not cut mid-stream on {bad}: the cancel kind is not measured",
                    "cancel VOID", line)
            line["results"].append("cancelled: listed")
            line["class"] = "listed"
            continue
        p, c = ar["prompt_tokens"], ar["cached_tokens"]
        lo, hi, o, spec = start_window(r, A, p)
        line.update(expected=f"{o['boundary']} of {o['source']}" + (" (its prompt end)" if spec["mode"] == "src_end"
                                                                     else ""),
                    window=[lo, hi], got={arm: rows[rid].get("cached_tokens") for arm, rows in by.items() if rid in rows})
        same = lr["input_sha256"] == ar["input_sha256"]
        # 1. reuse
        reuse["compared" if same else "listed"] += 1
        if same and c < lr["cached_tokens"]:
            out("FAIL", f"{rid}: reuse apc {c} < legacy {lr['cached_tokens']}", "reuse FAIL", line)
        elif not same:
            line["results"].append("reuse listed (inputs differ)")
        if o["source"] in cancelled and c > 0 and not lr["cached_tokens"]:
            forgot.add(r["kind"])       # legacy keeps nothing after a cancel: the two arms cannot start equal
        # 2. start: where the schedule says, and the usage equal to the worker's route line
        if spec["mode"] == "abs" and r["expect"]["text_only"] and p != r["expect"]["tokens"]:
            out("VOID", f"{rid}: served prompt_tokens {p} != frozen {r['expect']['tokens']} (the written-down position "
                        f"cannot be trusted)", "start VOID (token parity)", line)
        elif not lo <= c <= hi:
            out("FAIL", f"{rid}: apc started at {c}, the schedule says [{lo}, {hi}] ({line['expected']})", "start FAIL",
                line)
        route = (ar.get("routes") or [{}])[-1].get("restored_tokens")
        if route != c:
            out("FAIL", f"{rid}: apc usage says {c} cached, its route line {route}", "start FAIL (route)", line)
        # 3. equality between arms (an extra prefill cut in this or an earlier request of the case explains a difference)
        cuts = case_cuts.setdefault(r["case"], [])
        cuts += [(rid, x) for x in extra_cuts(r, ar)]
        if same and lr["cached_tokens"] == c and \
                partition(case_rows["legacy"][r["case"]], rid) == partition(case_rows["apc"][r["case"]], rid):
            li, ai = lr["identity"], ar["identity"]
            if li == ai and strip_ids(lr["reply"]["tool_calls"]) == strip_ids(ar["reply"]["tool_calls"]):
                compared[r["kind"]] += 1
                warm[r["kind"]] += c > 0
                line["results"].append("compared equal")
                line["class"] = "compared_warm" if c > 0 else "compared_cold_only"
            elif cuts:
                line["results"].append(f"listed: answers differ, other prefill partition (extra cuts {cuts})")
                line["class"] = "listed"
            else:
                out("FAIL", f"{rid}: equal start {c} and history, different answers "
                            f"({[k for k in li if li[k] != ai.get(k)]})", "equality FAIL", line)
                line["class"] = "differs"
        else:
            line["results"].append("listed")
            line["class"] = "listed"
        # 4. answers: media, own codes, another chat's codes; the cold control
        for arm in ("legacy",) + APC_ARMS:
            x = (by.get(arm) or {}).get(rid)
            if x is None:
                continue
            content = x["reply"].get("content") or ""
            if r["answer"]:
                g, wrong = media_grade(content, r["answer"])
                if g != "pass":
                    out("FAIL" if g == "fail" else "VOID", f"{rid} {arm}: the answer {content[:80]!r} "
                        + (f"names {wrong} instead" if g == "fail" else "is unscorable (no content, or no single right "
                                                                       "colour and shape)")
                        + f"; the media show {r['answer']['colour']} {r['answer']['shape']}", f"media {g.upper()} ({arm})",
                        line)
            elif arm == "apc" and r["asks_marker"] and not content:
                out("VOID", f"{rid} apc: no content (cut while thinking): the marker check proves nothing",
                    "marker VOID", line)
            fm = foreign_codes(content, r["case"], r["chat"], chats)
            if fm:
                out("FAIL", f"{rid} {arm}: the answer quotes another chat's code {fm}", f"marker FAIL ({arm})", line)
        cold = (C or {}).get(rid)
        if r["fact"] and r["fact"] not in (ar["reply"].get("content") or ""):
            has = cold is not None and r["fact"] in (cold["reply"].get("content") or "")
            out("FAIL" if has else "VOID", f"{rid} apc: the answer lacks its own planted code {r['fact']}"
                + (" which apc-cold gives" if has else " (apc-cold lacks it too)"), "planted code", line)
        if asks_tool(r) and not called_as_asked(ar["reply"]):     # stage 3: listed or compared, its own check
            has = called_as_asked(lr["reply"])                    # the reference arm makes it: APC changed it
            out("FAIL" if has else "VOID", f"{rid} apc: no {TOOL_ASKED['name']} call with {TOOL_ASKED['arguments']} "
                f"(calls {strip_ids(ar['reply'].get('tool_calls'))})"
                + (" which legacy makes" if has else " (legacy does not make it either)"), "tool call", line)
        if cold is not None:
            if cold["input_sha256"] == ar["input_sha256"]:
                line["first_diff_vs_cold"] = first_diff(ar["reply"], cold["reply"])
            if cold["cached_tokens"]:
                out("VOID", f"{rid}: apc-cold started at {cold['cached_tokens']}, not cold", "cold VOID", line)
        # 6. image chats with thinking on: from turn 2 on, only the last turn's new tokens (from the chosen position)
        if r["kind"] == "image_think" and r["turn"] != "1" and c < lo:
            out("FAIL", f"{rid}: apc read {p - c} tokens, the last turn adds at most {p - lo}", "image-thinking FAIL",
                line)
    # 5. known positive: `old` asserts the old colour and not the new one
    for r in (x for x in sdoc["requests"] if x["old_answer"]):
        w = words(((O or {}).get(r["rid"]) or {}).get("reply", {}).get("content"))
        if O is None or r["old_answer"]["colour"] not in w or r["answer"]["colour"] in w:
            voids.append(f"{r['rid']}: `old` does not answer the old colour {r['old_answer']['colour']} alone (known "
                         f"positive did not fire, or no `old` record: the media check proves nothing)")
    if C is None:
        voids.append("no `apc-cold` record: the cold control is missing")
    na = sdoc.get("not_applicable")              # stage 3: a text-only schedule names what does not apply
    missing = [k for k, n in compared.items() if n == 0 and k not in forgot and not (na and k in na["kinds"])]
    if missing:
        voids.append(f"case kinds without a compared pair: {missing}")
    verdict = "FAIL" if fails else "VOID" if voids else "PASS"
    counts = {k: sum(1 for ln in table if ln.get("class") == k)
              for k in ("compared_warm", "compared_cold_only", "listed", "differs", "skipped")}
    return {"schema": SCHEMA_VERDICT, "verdict": verdict, "schedule_sha256": ssha, "model": sdoc["model"],
            "fails": fails, "voids": voids, "counts": counts, "not_applicable": na, "compared_per_kind": compared,
            "no_pair_kinds": [k for k in CASE_KINDS if k in forgot and not compared[k]],
            "cold_only_kinds": [k for k in CASE_KINDS if compared[k] and not warm[k]], "reuse_coverage": reuse,
            "table": table, "records": {arm: {k: rec.get(k) for k in ("schedule_sha256", "registry_sha256", "instrument_sha256",
                                                                       "args", "pins")} for arm, rec in recs.items()}}


def arm_set_problems(recs: dict) -> list:
    """The arm table's pins for `legacy` and `old`; `apc` and `apc-cold` of one build and the same settings."""
    p = [f"{arm}: {x}" for arm, want in DEFAULT_PINS.items() if arm in recs
         for x in pin_problems(recs[arm]["pins"], want["vlm"], want["serve"])]
    if "apc-cold" in recs:
        def key(rec):
            return (rec.get("pins"), rec.get("registry_sha256"), rec.get("instrument_sha256"),
                    {k: v for k, v in (rec.get("args") or {}).items() if k != "arm"})
        if key(recs["apc"]) != key(recs["apc-cold"]):
            p.append("apc and apc-cold are not one build with the same settings (pins, registry, instrument, arguments)")
    return p


def cmd_compare(a) -> int:
    try:
        sdoc, ssha = load_schedule(a.schedule)
        recs, p = {}, []
        for arm in ARMS:
            path = getattr(a, arm.replace("-", "_"))
            if path:
                recs[arm] = json.loads(Path(path).read_text())
                p += record_problems(recs[arm], arm, sdoc, ssha)
        if "legacy" not in recs or "apc" not in recs:
            p.append("compare needs the legacy and apc records")
        p += [] if p else arm_set_problems(recs)
        if p:
            raise Refused("; ".join(p[:6]))
        if Path(a.out).exists():
            raise Refused(f"{a.out} exists")
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    v = compare(recs, sdoc, ssha)
    W.write_new(Path(a.out), v)
    print("| request | kind | expected | got | window | result |\n|---|---|---|---|---|---|")
    for ln in v["table"]:
        print(f"| {ln['rid']} | {ln['kind']} | {ln.get('expected', '-')} | {ln.get('got', '-')} | {ln.get('window', '-')} | "
              f"{'; '.join(ln['results'])} |")
    print(f"counts: {v['counts']}" + (f"; not applicable ({v['not_applicable']['why']}): kinds "
                                      f"{v['not_applicable']['kinds']}, controls {v['not_applicable']['controls']}"
                                      if v.get("not_applicable") else ""))
    print(f"{v['verdict']}: {len(v['fails'])} FAIL, {len(v['voids'])} VOID")
    return VERDICT_RC[v["verdict"]]


# ================================================================================================== Part S: the witness
def twin_of(wrec: dict, apcs: list):
    """The unwitnessed apc record of the same build (pins, registry), schedule and settings."""
    def key(rec):
        return (rec.get("pins"), rec.get("registry_sha256"), rec.get("schedule_sha256"), rec.get("model"),
                {k: v for k, v in (rec.get("args") or {}).items() if k != "witness"})
    return next((r for r in apcs if key(r) == key(wrec)), None)


def route_start(row: dict):
    """A cancelled request's start: the restored tokens of its route line (None when the row holds none)."""
    return ((row.get("routes") or [{}])[-1]).get("restored_tokens")


def witness_verdict(pairs: list, sdoc: dict, ssha: str) -> dict:
    """PASS: every warm request has a witness row, every row is equal, the known positives fire, every way occurs, and
    each witnessed run starts and answers as its unwitnessed twin. A differing row: FAIL. A way or a positive that does
    not occur, or another start / answer without a differing row: VOID, named."""
    by = {r["rid"]: r for r in sdoc["requests"]}
    fails, voids, table, ways, fired, costs = [], [], [], set(), set(), []
    written, generated, maybe = {"prefill": 0, "replay": 0, "decode": 0}, [], []
    # stage 3 (Sol 11): the ways that apply to the frozen schedule (a text-only schedule has no restore after a medium)
    na_ways = list((sdoc.get("not_applicable") or {}).get("witness_ways") or [])
    need_ways = [k for k in WITNESS_WAYS if k not in na_ways]
    for wrec, twin in pairs:
        tag, twins = f"max_hot {wrec['args'].get('apc_max_hot')}", {x["rid"]: x for x in twin["rows"]}
        bad_cases = set()
        for x in wrec["rows"]:
            rid, case, ents = x["rid"], x["case"], x.get("witness") or []
            line = {"rid": rid, "run": tag, "restores": [], "results": []}
            table.append(line)
            if x.get("skipped"):
                voids.append(f"{tag} {rid}: not sent ({x['skipped']}): its restores are not witnessed")
                line["results"].append("skipped")
                continue
            for e in ents:
                if e.get("event") == "label":
                    fails.append(f"{tag} {rid}: the record left at {e.get('boundary')} is labelled with other tokens "
                                 f"than the request wrote")
                    bad_cases.add(case)
                if e.get("event") == "cut" and e.get("equal") is not True:
                    fails.append(f"{tag} {rid}: the cut to the prompt end at {e.get('boundary')} ({e.get('where')}) "
                                 f"differs from its prompt-end copy: {e.get('diffs')}")
                    bad_cases.add(case)
                c = e.get("check")
                b = e.get("boundary")
                if e.get("event") == "select" and not c and isinstance(b, int) and b > 0:
                    fails.append(f"{tag} {rid}: restored at {b} ({e.get('route')}) and no witness row for that restore")
                    bad_cases.add(case)
                    line["results"].append("witness MISSING")
                if not c:
                    continue
                if (c.get("copies_for_key") or 0) > 1 and c.get("copies_equal") is not True:
                    c = {**c, "equal": False, "reason": c.get("reason") or "copies for this key not shown equal"}
                ways |= set(c.get("ways") or [])
                fired |= {k for k, v in (c.get("positives") or {}).items() if v is True}
                costs.append((c.get("boundary"), c.get("witness_s"), e.get("held_bytes")))
                below = c.get("rows_below_written_by")       # stage 3 (D 4): how the reused rows had been written
                for how in below if isinstance(below, list) else ["unknown"]:
                    written[how] = written.get(how, 0) + 1
                if isinstance(below, list) and "decode" in below:
                    # stage 3 (Sol 11): several matching copies give the union of their writers, marked ambiguous: a
                    # request whose reused rows may have been written by decoding is named too, apart
                    (maybe if c.get("written_by_ambiguous") else generated).append(
                        f"{tag} {rid} at {c.get('boundary')} ({c.get('route')})")
                line["restores"].append({k: c.get(k) for k in ("route", "boundary", "retained_before", "kinds",
                                                                "rows_below_written_by", "rows_after_written_by",
                                                                "equal", "witness_s")})
                if not c.get("equal"):
                    why = (f"no witness copy ({c.get('reason')}; {c.get('other_media_copies')} of other media)"
                           if c.get("missing") else f"state {c.get('state_diffs')}, continuation "
                                                    f"{c.get('continuation_diffs')}"
                           + (f" ({c['reason']})" if c.get("reason") else ""))
                    fails.append(f"{tag} {rid}: the restore at {c.get('boundary')} ({c.get('route')}) differs from "
                                 f"its witness: {why}")
                    bad_cases.add(case)
                line["results"].append(f"{c.get('route')}@{c.get('boundary')} {'equal' if c.get('equal') else 'DIFFERS'}")
            got = x.get("cached_tokens")
            if isinstance(got, int) and got > 0 and not any((e.get("check") or {}).get("boundary") == got for e in ents):
                fails.append(f"{tag} {rid}: warm ({got} tokens reused) and no witness row for that restore")
                bad_cases.add(case)
                line["results"].append("witness MISSING")
            t = twins.get(rid) or {}
            if by[rid]["cancel"]:                 # its start (the route line) only: the partial answer is timing
                got, want = route_start(x), route_start(t)
                differs = got is None or got != want
            else:
                want = t.get("cached_tokens")
                differs = want != got or t.get("identity") != x.get("identity")
            if differs:
                if case in bad_cases:
                    line["results"].append("start / answer differs from the unwitnessed run (a differing row above)")
                else:
                    voids.append(f"{tag} {rid}: start {got} / answer differ from the unwitnessed apc record "
                                 f"(start {want}) without a differing row: the witness changed it")
                    line["results"].append("changed by the witness?")
    voids += [f"known positive `{k}` never detected ({sdoc['model']})" for k in WITNESS_POSITIVES if k not in fired]
    voids += [f"way `{k}` did not occur" for k in need_ways if k not in ways]
    verdict = "FAIL" if fails else "VOID" if voids else "PASS"
    secs = [s for _, s, _ in costs if isinstance(s, (int, float))]
    return {"schema": SCHEMA_WITNESS_VERDICT, "verdict": verdict, "schedule_sha256": ssha, "model": sdoc["model"],
            "fails": fails, "voids": voids, "ways": sorted(ways), "positives": sorted(fired), "table": table,
            # restores counted once per way their reused rows had been written (one restore may count under two)
            "rows_below_written_by": written, "reused_generated_rows": generated,
            "maybe_reused_generated_rows": maybe, "ways_required": need_ways,
            "ways_not_applicable": {k: (sdoc.get("not_applicable") or {}).get("why") for k in na_ways},
            "costs": {"restores": len(costs), "witness_s_max": max(secs, default=None),
                      "witness_s_mean": round(sum(secs) / len(secs), 3) if secs else None,
                      "largest_boundary": max((b for b, _, _ in costs if isinstance(b, int)), default=None),
                      "held_bytes_max": max((h for _, _, h in costs if isinstance(h, int)), default=None)},
            "records": [{k: w.get(k) for k in ("instrument_sha256", "args", "pins", "witness")} for w, _ in pairs]}


def cmd_witness_verdict(a) -> int:
    try:
        sdoc, ssha = load_schedule(a.schedule)
        wrecs = [json.loads(Path(f).read_text()) for f in a.witnessed]
        apcs = [json.loads(Path(f).read_text()) for f in a.apc]
        p = [x for r in wrecs for x in record_problems(r, "apc", sdoc, ssha, witnessed=True)]
        p += [x for r in apcs for x in record_problems(r, "apc", sdoc, ssha)]
        pairs = [(r, twin_of(r, apcs)) for r in wrecs]
        p += [f"witnessed record {i + 1}: no unwitnessed apc record of the same build, schedule and settings"
              for i, (_, t) in enumerate(pairs) if t is None]
        if p:
            raise Refused("; ".join(p[:6]))
        if Path(a.out).exists():
            raise Refused(f"{a.out} exists")
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    v = witness_verdict(pairs, sdoc, ssha)
    W.write_new(Path(a.out), v)
    print("| request | run | restores (route, boundary, retained end, kinds, rows after written by, equal, s) | result |"
          "\n|---|---|---|---|")
    for ln in v["table"]:
        rs = "; ".join(f"{r['route']} {r['boundary']} <{r['retained_before']} {r['kinds']} {r['rows_after_written_by']} "
                       f"{r['equal']} {r['witness_s']}" for r in ln["restores"]) or "-"
        print(f"| {ln['rid']} | {ln['run']} | {rs} | {'; '.join(ln['results']) or '-'} |")
    print(f"reused rows written by: {v['rows_below_written_by']}; requests reusing a generated row: "
          f"{v['reused_generated_rows'] or 'none'}; that may have (several copies, ambiguous): "
          f"{v['maybe_reused_generated_rows'] or 'none'}; ways not applicable: {v['ways_not_applicable'] or 'none'}")
    print(f"{v['verdict']}: {len(v['fails'])} FAIL, {len(v['voids'])} VOID")
    return VERDICT_RC[v["verdict"]]


# ================================================================================================================= capacity
# Part C reads the pool from the worker's per-request memory report (the `SABLE_APC request=<id> memory {...}` line).
# Stage 1 publishes windows and losses ({chat_boundary, reason}); the names below are asked of the build (slice A):
POOL_RECORDS = "records"           # [{chat_id, kind: chat | branch | root, tokens}] after the request's retire
POOL_BACKINGS = "kv_backings"      # distinct KV backings in the pool, retained views included
LOSS_CHAT = "chat_id"              # each loss: {chat_id, reason, ...}
CAP_LAYOUT = (("A", 1), ("B", 1), ("C", 1), ("A", 2), ("B", 2), ("C", 2), ("completions", 1), ("D", 1), ("B", 3),
              ("C", 3), ("D", 2), ("A", 3))
CAP_D_SEED = 3514
COMPLETIONS_PROMPT = "Write one sentence about the sea."


def pool_facts(report) -> dict | None:
    """The pool after a request's retire: records, distinct backings, losses. None when the report lacks the names."""
    if not isinstance(report, dict) or not isinstance(report.get(POOL_RECORDS), list) \
            or not S1._is_int(report.get(POOL_BACKINGS)):
        return None
    recs = [x for x in report[POOL_RECORDS] if isinstance(x, dict)]
    losses = [x for x in report.get("losses") or [] if isinstance(x, dict)]
    return {"records": recs, "chat_ids": sorted(str(x.get("chat_id")) for x in recs if x.get("kind", "chat") == "chat"),
            "extra": sorted(f"{x.get('kind')}:{x.get('chat_id')}" for x in recs if x.get("kind", "chat") != "chat"),
            "backings": report[POOL_BACKINGS], "lost": [str(x[LOSS_CHAT]) for x in losses if x.get(LOSS_CHAT)],  # pool order
            "unnamed_losses": [x for x in losses if not x.get(LOSS_CHAT)]}


def old_versions(report: dict, sid, before: dict, held: set) -> tuple:
    """A turn that replaces the model's answer is an edit: the chat's record as it was (`before`: chat id -> tokens) is
    kept as a branch while there is room, or its loss is recorded (`rewound`). Returns the report without those records
    and losses, and the sizes of the old versions held after the request. `held`: those of the request before."""
    known = held | {before.get(str(sid))}
    is_old = lambda x: x.get("kind") == "branch" and x.get("tokens") in known             # noqa: E731
    own = lambda x: str(x.get(LOSS_CHAT)) == str(sid) and x.get("reason") == "rewound"    # noqa: E731
    gone = lambda x: not x.get(LOSS_CHAT) and x.get("chat_boundary") in held              # noqa: E731
    recs = [x for x in report[POOL_RECORDS] if isinstance(x, dict)]
    old = [x for x in recs if is_old(x)]
    rest = {**report, POOL_RECORDS: [x for x in recs if not is_old(x)], POOL_BACKINGS: report[POOL_BACKINGS] - len(old),
            "losses": [x for x in report.get("losses") or [] if isinstance(x, dict) and not own(x) and not gone(x)]}
    return rest, {x["tokens"] for x in old}


def quoted_tokens_extra(body: dict, template_kwargs: dict) -> int:
    """How many tokens longer the server's prompt is than the plain tokenizer's, for one text body: a special token quoted
    in a message stays text on the server (C461), and the capacity corpus is source code that quotes some."""
    try:
        from huggingface_hub import snapshot_download  # noqa: E402  lazy: heavy
        from mlx_vlm.prompt_provenance import recertify_request  # noqa: E402  lazy: heavy
    except ImportError as e:
        raise Refused(f"the server's prompt encoding cannot be imported: {e}") from e
    r = recertify_request({**body, "chat_template_kwargs": template_kwargs},
                          snapshot_download(s34.V_TOKENIZER, local_files_only=True))
    if not r["new_ids"] or not r["today_ids"] or not r["profile"]:
        raise Refused(f"the server's encoding of a capacity body is not known (profile {r['profile']}, "
                      f"rejected {r['rejected']})")
    return len(r["new_ids"]) - len(r["today_ids"])


def cmd_freeze_capacity(a, tokenizer=None, corpus=None, quoted_extra=quoted_tokens_extra) -> int:
    """Stage 1's roster (A, B, C at 255K, its builders and sizes, the media-free check) plus a fourth chat D from the
    same corpus and builder, C t3 and D t2, and one `/v1/completions` request, in CAP_LAYOUT order. The frozen lengths are
    the server's (`quoted_tokens_extra`)."""
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        bad = [x for x in getattr(a, "extra_record", None) or [] if not re.fullmatch(r"(branch|root):\S+", x)]
        if bad:
            raise Refused(f"--extra-record {bad}: not <branch|root>:<chat_id>")
        s1, s1_sha = W.load_json_sha(a.s1_capacity)
        if s1.get("schema") != S1.SCHEMA_CAPACITY or S1.capacity_doc_problems(s1):
            raise Refused(f"{a.s1_capacity} is not a valid stage 1 capacity roster")
        bodies = {}
        for r in s1["requests"]:
            if r["chat"] in "ABC":
                bodies[(r["chat"], r["turn"])] = (s1["bodies"][r["body_sha256"]], r["headers"], r["frozen_prompt_tokens"])
        tkw = s1["template_kwargs"]
        tok = tokenizer if tokenizer is not None else S1._cap_tok(a)
        if corpus is None:
            c = s1["corpus"]
            corpus, got = s34.corpus_text(S1.corpus_root(c, Path(a.repo)), c["commit"])
            if got["sha256"] != c["sha256"]:
                raise Refused("the corpus does not reproduce the stage 1 roster's sha256")
        sz, media = s1["sizes"], s1["media_check"]["token_ids"]
        rng, taken = random.Random(CAP_D_SEED), [(w["offset"], w["offset"] + w["chars"]) for w in s1["windows"].values()]
        for draw in range(S1.CAP_WINDOW_TRIES):
            o = rng.randint(0, len(corpus) - sz["window_chars"] - 1)
            if not all(o + sz["window_chars"] <= s or o >= e for s, e in taken):
                continue
            n, _ = S1.cap_size_prompt(tok, corpus[o: o + sz["window_chars"]], sz["target_tokens"], sz["tolerance_tokens"], tkw)
            d1 = s34.cap_messages(corpus[o: o + n])
            if not S1.media_hits(S1.cap_chat_ids(tok, d1, tkw), media):
                break
        else:
            raise Refused("chat D: no media-free disjoint corpus window")
        msgs = {("D", 1): d1, ("D", 2): s34.cap_turn2(d1)}
        c2 = bodies[("C", 2)][0]["messages"]
        # C t3: a tool-call turn (a fixed call and its result), no `tools` list, so that the prefix stays
        msgs[("C", 3)] = c2 + [{"role": "assistant", "content": "", "tool_calls": [PLACEHOLDER_CALL]},
                               {"role": "tool", "tool_call_id": PLACEHOLDER_CALL["id"], "content": TOOL_RESULT}]
        reqs, out_bodies = [], {}
        for chat, turn in CAP_LAYOUT:
            if chat == "completions":
                b = {"model": CAP_MODEL, "prompt": COMPLETIONS_PROMPT, "max_tokens": 64, "temperature": 0.0, "seed": 0}
                hdr, n_tok = {}, None
            elif (chat, turn) in bodies:
                b, hdr, n_tok = bodies[(chat, turn)]
            else:
                m = msgs[(chat, turn)]
                ids = S1.cap_chat_ids(tok, m, tkw)
                if S1.media_hits(ids, media):
                    raise Refused(f"{chat} t{turn}: media placeholder tokens")
                b = s34.body(m)
                hdr = bodies[(chat, 1)][1] if chat in "ABC" else {SESSION_HEADER: "m87s2-capacity-D"}
                n_tok = len(ids)
            if n_tok is not None:
                n_tok += quoted_extra(b, tkw)
            sha = sha256_bytes(canon(b))
            out_bodies[sha] = b
            reqs.append({"id": f"capacity/{chat}/t{turn}", "chat": chat, "turn": turn, "body_sha256": sha,
                         "headers": hdr, "frozen_prompt_tokens": n_tok,
                         "endpoint": "/v1/completions" if chat == "completions" else "/v1/chat/completions"})
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    doc = {"schema": SCHEMA_CAPACITY, "model": CAP_MODEL, "source_s1": {"sha256": s1_sha, "path": portable(a.s1_capacity)},
           "sizes": sz, "template_kwargs": tkw, "d_window": {"seed": CAP_D_SEED, "draw": draw, "offset": o, "chars": n},
           "expected_extra_records": sorted(getattr(a, "extra_record", None) or []), "requests": reqs,
           "bodies": out_bodies,
           "rule": "graded only at 45 GiB, apc_max_hot 1 or 2 and the frozen prompt_tokens; nothing is lost before D "
                   "t1; every second turn reuses >= 99 % of its previous prompt whatever is reported lost, and so does "
                   "every later turn of a chat that stays; from D t1 on the least recently used chats are displaced, in "
                   "that order (A first), and never while an old version of a chat is kept (every later turn replaces the "
                   "model's answer, so it is an edit); a dropped chat then reads from the start; C t3 is a tool-call turn"}
    W.write_new(out, doc)
    print(json.dumps({"out": str(out), "requests": [r["id"] for r in reqs]}))
    return EXIT_PASS


def capacity_gate(doc: dict, rows: list, limit_bytes: int, max_hot: int = 2) -> dict:
    fails, voids, order, alive = [], [], [], set()
    before, held, displaced = {}, set(), False  # each chat's record size and the old versions held, as last reported
    prev, blind, pressure = {}, False, False    # blind: a report without pool facts -- membership unknown from then on
    if limit_bytes != LIMIT_GB << 30 or max_hot not in (1, 2):
        voids.append(f"limit {limit_bytes} bytes / apc_max_hot {max_hot}: graded only at {LIMIT_GB} GiB and 1 or 2")
    for x in rows:
        rid, chat, cached = x["id"], x["chat"], x["cached_tokens"]
        rep = x.get("memory")
        ws = (rep or {}).get("windows")
        bad = S1.window_set_problems(ws)
        if bad:
            voids.append(f"{rid}: memory windows unreadable ({bad[:2]})")
        for w in ws or []:
            b = S1.window_bound(w)
            if b is not None and b > limit_bytes:
                fails.append(f"{rid}: {w.get('kind')} window {b} bytes above the limit {limit_bytes}")
        if x.get("frozen_prompt_tokens") is not None and x["prompt_tokens"] != x["frozen_prompt_tokens"]:
            voids.append(f"{rid}: served prompt_tokens {x['prompt_tokens']} != frozen {x['frozen_prompt_tokens']}")
        pressure |= (chat, x["turn"]) == ("D", 1)
        if chat == "completions" and not any((w or {}).get("kind") in ("prefill", "decode") for w in ws or []):
            voids.append(f"{rid}: no prefill or decode window between admission and retire (its work is not observed)")
        if chat in prev:
            short = cached < REUSE_MIN * prev[chat]
            if x["turn"] == 2 and short:              # a second turn reaches 99 % whatever is reported lost
                fails.append(f"{rid}: second turn reused {cached} < {REUSE_MIN:.0%} of {prev[chat]}")
            elif x["turn"] != 2 and chat not in alive:
                if cached > COLD_SLACK:
                    fails.append(f"{rid}: {chat} was dropped, yet its next turn reused {cached}")
            elif short:
                (voids if blind else fails).append(f"{rid}: reused {cached} < {REUSE_MIN:.0%} of {prev[chat]}"
                                                   + (" (the pool's drops are not observable)" if blind else ""))
        kept = set()
        if pool_facts(rep) is not None:
            sizes = {str(z.get("chat_id")): z.get("tokens") for z in rep[POOL_RECORDS]
                     if isinstance(z, dict) and z.get("kind", "chat") == "chat"}
            rep, now = old_versions(rep, x["sessions"].get(chat), before, held)
            kept, before, held = held & now, sizes, now
        facts = pool_facts(rep)
        if facts is None:
            if chat != "completions":       # the /v1/completions row's pool facts are checked when it publishes them
                voids.append(f"{rid}: the memory report does not publish {POOL_RECORDS} / {POOL_BACKINGS}")
            blind = True
        else:
            names = [next((c for c, s in x["sessions"].items() if s == lost), lost) for lost in facts["lost"]]
            lru = [c for c in order if c in alive and c != chat]
            if names and (chat == "completions" or not pressure):
                fails.append(f"{rid}: lost {names} " + ("on the /v1/completions request" if chat == "completions"
                                                        else "before the fourth chat came"))
            elif names != lru[: len(names)]:
                fails.append(f"{rid}: dropped {names}, the least recently used chats are {lru[: len(names)]}")
            if names and kept:
                fails.append(f"{rid}: dropped {names} while an old version of a chat was kept ({sorted(kept)} tokens)")
            displaced |= pressure and bool(names)
            alive -= set(names)
            if facts["unnamed_losses"]:
                fails.append(f"{rid}: a loss without a chat id {facts['unnamed_losses'][:2]}")
            want = sorted(x["sessions"][c] for c in alive | ({chat} if chat != "completions" else set()))
            if facts["chat_ids"] != want:
                (voids if blind else fails).append(
                    f"{rid}: pool records {facts['chat_ids']} != the chats that should be there {want} (a chat lost "
                    f"without a reason, or an extra record)" + (" after a report without pool facts" if blind else ""))
            if facts["extra"] != sorted(doc.get("expected_extra_records") or []):
                fails.append(f"{rid}: records not written down before the run: {facts['extra']}")
            if facts["backings"] != len(facts["records"]):
                fails.append(f"{rid}: {facts['backings']} KV backings for {len(facts['records'])} records")
        if chat == "completions":
            continue
        alive.add(chat)
        order = [c for c in order if c != chat] + [chat]
        prev[chat] = x["prompt_tokens"]
    if pressure and not blind and not displaced:
        voids.append("from the fourth chat on nothing was displaced (no pressure at this limit)")
    if not any(x["chat"] == "completions" and (x.get("memory") or {}).get("windows") for x in rows):
        voids.append("the /v1/completions request has no memory report (its charge is not observable)")
    verdict = "FAIL" if fails else "VOID" if voids else "PASS"
    return {"verdict": verdict, "fails": fails, "voids": voids}


def cmd_capacity(a, live_factory=None) -> int:
    a.arm, a.model, a.session_max = "apc", CAP_MODEL, None
    try:
        pre = preflight(a, capacity=True)
        doc, csha = W.load_json_sha(a.capacity)
        if doc.get("schema") != SCHEMA_CAPACITY or [(r["chat"], r["turn"]) for r in doc["requests"]] != list(CAP_LAYOUT):
            raise Refused(f"{a.capacity}: not a {SCHEMA_CAPACITY} roster in CAP_LAYOUT order")
        live = (live_factory or Live)(pre["wt"], pre["registry"], pre["doc"], pre["wt"] / "logs" / "main_model.log",
                                      dict(APC_ENV))
        if live.ports_busy():
            raise Refused(f"ports busy before launch: {live.ports_busy()}")
    except (Refused, OSError, ValueError, KeyError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    limit, out = int(a.apc_memory_limit_gb * (1 << 30)), Path(a.out)
    sessions = {r["chat"]: (r.get("headers") or {}).get(SESSION_HEADER) for r in doc["requests"] if r["chat"] != "completions"}
    rec = {"schema": SCHEMA_CAPACITY_RESULT, "capacity_sha256": csha, "registry_sha256": pre["registry_sha256"],
           "instrument_sha256": SCRIPT_SHA256, "args": arm_args("apc", a), "pins": pre["pins"], "limit_bytes": limit,
           "rows": [], "status": "running", "power_start": live.power(), "started": s34.now()}
    transport, watch = [], s34.Watch(len(doc["requests"]), "m87s2/capacity")

    def save():                     # written row by row: an interruption or a grading error leaves the record
        s34.atomic_write(out, scrub(rec))

    def body(wlog):
        for r in doc["requests"]:
            b = doc["bodies"][r["body_sha256"]]
            off0 = live.log_size(wlog)
            try:
                res = (live.completions(b, a.timeout) if r["endpoint"] == "/v1/completions"
                       else live.chat(r["id"], r["headers"], b, a.timeout))
            except Transport as e:
                transport.append(f"{r['id']}: {e}")
                raise
            text = live.log_window(wlog, off0, live.log_size(wlog))
            mem = S1.parse_memory(text).get(res.get("response_id"))
            cached = res.get("cached_tokens")
            cached = cached if isinstance(cached, int) else cached_of(res.get("usage") or {})
            rec["rows"].append({"id": r["id"], "chat": r["chat"], "turn": r["turn"], "headers": r["headers"],
                                "sessions": sessions, "prompt_tokens": res.get("prompt_tokens"), "cached_tokens": cached,
                                "frozen_prompt_tokens": r["frozen_prompt_tokens"], "response_id": res.get("response_id"),
                                "memory": mem, "wall_s": res.get("wall_s")})
            save()
            if r["chat"] != "completions" and not (isinstance(res.get("prompt_tokens"), int) and isinstance(cached, int)):
                raise Abort(f"{r['id']}: malformed response (prompt_tokens / cached_tokens not integers)")
            watch.rows.append({"finish_reason": res.get("finish_reason"), "completion_tokens": res.get("completion_tokens")})
            say(f"capacity {r['id']}: prompt {res.get('prompt_tokens')} cached {cached}")
    rc = session(live, pre, a, rec, rec, watch, body)
    rec["status"] = "complete" if rc == EXIT_PASS else "aborted"
    if rc != EXIT_PASS:
        stopped = rec["stop"].get("launch_pids_alive") == [] and rec["stop"].get("router_port_free")
        if transport:                  # a transport error is a failed check (FAIL), once the launch is stopped
            rec["gate"], rc = {"verdict": "FAIL", "fails": [f"transport error: {transport[0]}"], "voids": []}, \
                EXIT_FAIL if stopped else rc
            print(f"FAIL: transport error {transport[0]}")
        W.write_new(aborted_path(out), scrub(rec))
        save()
        return rc
    try:
        rec["gate"] = capacity_gate(doc, rec["rows"], limit, a.apc_max_hot)
    except Exception as e:  # noqa: BLE001 — a grading error keeps the record (rows on disk), never a verdict
        rec["gate"] = {"verdict": None, "error": f"{type(e).__name__}: {e}"}
        save()
        print(f"grading error: {rec['gate']['error']} (record kept: {out.name})", file=sys.stderr)
        return EXIT_ABORT
    save()
    print(f"{rec['gate']['verdict']}: " + "; ".join((rec["gate"]["fails"] + rec["gate"]["voids"])[:6]))
    return VERDICT_RC[rec["gate"]["verdict"]]


# ===================================================================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m87_s2_served", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--model", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--registry")
    f.add_argument("--tokenizer-factory")

    def served(p, capacity=False):
        p.add_argument("--arm-worktree", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--vlm-pin")
        p.add_argument("--serve-pin")
        p.add_argument("--apc-max-hot", type=int)
        p.add_argument("--apc-memory-limit-gb", type=float, default=LIMIT_GB if capacity else None)
        p.add_argument("--timeout", type=float, default=REQUEST_TIMEOUT_S)
        p.add_argument("--ready-timeout", type=float, default=300)
        p.add_argument("--worker-log")
    r = sub.add_parser("run")
    served(r)
    r.add_argument("--arm", required=True, choices=ARMS)
    r.add_argument("--model", required=True)
    r.add_argument("--schedule", required=True)
    r.add_argument("--session-max", type=int, default=SESSION_MAX)
    r.add_argument("--swap-model")
    r.add_argument("--cases", help="comma-separated case names: a smoke, never graded")
    r.add_argument("--witness", action="store_true", help="Part S: load the witness into the worker (arm apc only)")
    wv = sub.add_parser("witness-verdict")
    wv.add_argument("--schedule", required=True)
    wv.add_argument("--witnessed", action="append", required=True)
    wv.add_argument("--apc", action="append", required=True, help="the unwitnessed apc record(s) of the same build")
    wv.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--schedule", required=True)
    for arm in ARMS:
        c.add_argument(f"--{arm}", required=arm in ("legacy", "apc"))
    c.add_argument("--out", required=True)
    fc = sub.add_parser("freeze-capacity")
    fc.add_argument("--s1-capacity", required=True)
    fc.add_argument("--out", required=True)
    fc.add_argument("--repo", default=str(paths.repo_root()))
    fc.add_argument("--tokenizer-factory")
    fc.add_argument("--extra-record", action="append", help="<branch|root>:<chat_id>, a record the pool keeps")
    cp = sub.add_parser("capacity")
    served(cp, capacity=True)
    cp.add_argument("--capacity", required=True)
    a = ap.parse_args(argv)
    return {"freeze": cmd_freeze, "run": cmd_run, "compare": cmd_compare, "freeze-capacity": cmd_freeze_capacity,
            "capacity": cmd_capacity, "witness-verdict": cmd_witness_verdict}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
