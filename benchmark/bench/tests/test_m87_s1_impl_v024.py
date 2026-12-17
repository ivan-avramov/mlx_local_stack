"""M87 stage 1 I2 / I3, spec v0.2.4 (fix round 6, the designer's certified chain L24):

1. the exact restored-boundary bound includes each earlier request's retained history rendering (its messages + its
   carried reply rendered as history, no generation prompt): a continuation restoring into the carried reply is
   legitimate; one token past the rendered reply + HI_SLACK is still stale KV, and an edit before any reply still bounds
   at the edit point;
2. I3's roster builds every chat from a fresh corpus window whose V-tokenized ids hold no media placeholder token id of
   V's config (S35's bodies are no longer replayed); a window holding one is refused and the next disjoint one taken.

Fakes first; V's real tokenizer / config from the local HF cache where named (skipped with the reason when absent)."""
from __future__ import annotations

import argparse
import json
import random

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S

s34 = MS.s34


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("m87v024")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        w = S.make_world(root, mp)
        S.freeze(w, root)
    w["root"] = root
    return w


@pytest.fixture(scope="module")
def records(world):
    root = world["root"] / "runs"
    root.mkdir()
    out = {}
    for arm in MS.ARMS:
        rc, path, _ = S.run_arm(world, arm, root)
        assert rc == MS.EXIT_PASS, arm
        out[arm] = json.loads(path.read_text())
    return out


def ctx(world):
    sdoc, ssha, ids, isha = MS.load_schedule(world["schedule"])
    proof, psha = MS.load_proof(world["proof"])
    return sdoc, ssha, ids, isha, proof, psha


def verdict(world, recs, tok=None):
    return MS.compare(recs, *ctx(world), tokenizer=tok, source_reader=world["source_reader"])


def rows(rec, rid):
    return [r for p in rec["processes"] for r in p["rows"] if r["id"] == rid]


def frozen(world, rid):
    return next(r for r in world["schedule_doc"]["requests"] if r["id"] == rid)


def sent_ids(world, row):
    return list(world["ids"][row["id"]][: frozen(world, row["id"])["fixed_len"]]) + row["prompt_ids_tail"]


def set_boundary(world, recs, arm, rid, b):
    for row in rows(recs[arm], rid):
        row["route"]["restored_tokens"] = b
        row["partition"] = [b, row["route"]["prefill_tokens"], row["route"]["replayed_tokens"]]
        row["expected_prefix_sha256"] = MS.fingerprint(sent_ids(world, row), b)     # v0.2.5 label
        row["cached_tokens"] = b


def bound_msgs(v, arm, rid):
    return [x for x in v["checks"][f"expectations_{arm}"]["fail"] if f" {rid}:" in x
            and ("exact bound" in x or "exact upper bound" in x)]


def history_of(world, rec, rid, process=0):
    """The retained history rendering of `rid` as the fake server stores it: its sent messages + its own reply as the
    next request carries it, no generation prompt (FakeTok, the schedule's template kwargs)."""
    p = rec["processes"][process]["rows"]
    replies = {r["id"]: r["reply"] for r in p if isinstance(r.get("reply"), dict)}
    f = frozen(world, rid)
    msgs = MS.fill_messages(f["body"]["messages"], replies) + [MS.carried_message(replies[rid])]
    return MS.templated_ids(S.FakeTok(), msgs, f["body"].get("tools"), world["schedule_doc"].get("template_kwargs"),
                            add_generation_prompt=False)


# ================================================================================ 1. the exact bound (unit, synthetic)
def _synthetic(prompts: dict, gens: dict):
    reqs = [{"id": rid, "case": "c", "fixed_len": len(p)} for rid, p in prompts.items()]
    rows_ = {rid: {"id": rid, "prompt_ids_tail": [], "identity": {"completion_tokens": gens.get(rid)}} for rid in prompts}
    return {"requests": reqs}, dict(prompts), rows_


def test_exact_bound_reaches_through_the_retained_history_rendering():
    """j's prompt ends in a generation prompt (9); its history rendering replaces it with the rendered reply (8 ...).
    A continuation holds the history rendering whole, then its own turn: its common prefix with j's PROMPT stops at the
    generation prompt (the prompt-only bound), with j's HISTORY it reaches the reply's end."""
    gen_prompt = [9]
    j = list(range(100)) + gen_prompt
    hist = list(range(100)) + [8] * 40 + [7]                         # the carried reply rendered as history
    cont = hist + [5] * 30 + gen_prompt                               # the next turn
    sdoc, ids, rows_ = _synthetic({"j": j, "cont": cont}, {"j": 200, "cont": 10})
    assert MS.exact_hi(sdoc, ids, rows_)["cont"] == (100 + MS.HI_SLACK, "j")            # prompt-only: the defect
    his = MS.exact_hi(sdoc, ids, rows_, {"j": hist})
    assert his["cont"] == (len(hist) + MS.HI_SLACK, "j")
    req = {"id": "cont", "kind": "normal", "expect": {"new1": {"route": ["live"], "lo": 0, "require_windows": [],
           "require_any_windows": [], "forbid_windows": [], "require_losses": [], "forbid_losses": []}}}
    for b, ok in ((len(hist), True), (len(hist) + MS.HI_SLACK, True), (len(hist) + MS.HI_SLACK + 1, False)):
        row = {"route": {"route": "live", "restored_tokens": b}, "cached_tokens": b, "telemetry_problems": [],
               "apc_memory": {"windows": [], "losses": []}}
        v, _ = MS.cell_violations("new1", req, row, his["cont"])
        assert (not v) is ok, (b, v)
        if not ok:
            assert any("stale KV" in x for x in v)


def test_an_edit_before_any_reply_still_bounds_at_the_edit_point():
    """The history rendering extends nothing for a request diverging inside the earlier prompt (the edit point)."""
    j = list(range(100)) + [9]
    hist = list(range(100)) + [8] * 40 + [7]
    edit = list(range(60)) + [6] * 80 + [8] * 40 + [7, 5, 9]           # edited at 60, same reply carried after it
    sdoc, ids, rows_ = _synthetic({"j": j, "edit": edit}, {"j": 200, "edit": 10})
    assert MS.exact_hi(sdoc, ids, rows_, {"j": hist})["edit"] == (60 + MS.HI_SLACK, "j")


def test_history_renderings_skip_cancelled_and_reply_less_rows():
    sdoc = {"requests": [{"id": "a", "case": "c", "kind": "normal", "fixed_len": 0, "body": {"messages": [
        {"role": "user", "content": "q"}]}},
        {"id": "b", "case": "c", "kind": "cancel", "fixed_len": 0, "body": {"messages": [{"role": "user", "content": "q"}]}}]}
    tok = S.FakeTok()
    a_ids = MS.templated_ids(tok, [{"role": "user", "content": "q"}])
    rows_ = {"a": {"id": "a", "prompt_ids_tail": a_ids, "reply": {"content": "ans", "reasoning": "r", "tool_calls": []}},
             "b": {"id": "b", "prompt_ids_tail": a_ids, "reply": None}}
    h = MS.history_renderings(sdoc, {"a": [], "b": []}, rows_, tok, None)
    assert set(h) == {"a"}
    assert h["a"] == MS.templated_ids(tok, [{"role": "user", "content": "q"}, {"role": "assistant", "content": "ans"}],
                                      add_generation_prompt=False)


def test_history_renderings_refuse_a_tokenizer_that_does_not_reproduce_the_sent_ids(world, records):
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    by = MS.rows_of(records["new1"])
    with pytest.raises(MS.HistoryUnavailable, match="does not reproduce"):
        MS.history_renderings(sdoc, ids, by[1], S.DriftTok(), sdoc.get("template_kwargs"))
    v = MS.compare(records, sdoc, ssha, ids, isha, proof, psha, tokenizer=S.DriftTok())
    # v0.2.5: no prompt-only fallback -- compare refuses
    assert v["overall"] == "REFUSED" and v["exact_bound"]["history_rendering"] is False
    assert "does not reproduce" in v["exact_bound"]["reason"]


# ============================================================================ 1. the exact bound (served records, fakes)
def test_clean_records_pass_with_the_history_bound(world, records):
    v = verdict(world, S.deep(records), S.FakeTok())
    assert v["exact_bound"]["history_rendering"] is True, v["exact_bound"]
    assert v["overall"] == "PASS", {k: (c["verdict"], c["fail"][:2], c["inconclusive"][:2]) for k, c in v["checks"].items()}
    assert verdict(world, S.deep(records))["overall"] == "REFUSED"      # v0.2.5: no tokenizer -> refused


def test_a_continuation_restoring_into_the_carried_reply_passes(world, records):
    """alt/A/t2 carries alt/A/t1's served reply: a boundary at the end of t1's history rendering (+ HI_SLACK) is
    legitimate (the server's canonical retention) -- the prompt-only bound FAILs it (the certified-chain defect); one
    token past the rendered reply + HI_SLACK is stale KV under the v0.2.4 bound too."""
    rid, src = "alt/A/t2", "alt/A/t1"
    hist = history_of(world, records["new1"], src)
    t2 = sent_ids(world, rows(records["new1"], rid)[0])
    t1 = sent_ids(world, rows(records["new1"], src)[0])
    assert MS.lcp(hist, t2) == len(hist) and MS.lcp(t1, t2) < len(t1) and MS.lcp(t1, t2) + MS.HI_SLACK < len(hist) + 64
    edge = len(hist) + MS.HI_SLACK
    assert edge + 1 <= len(t2)
    ok = S.deep(records)
    set_boundary(world, ok, "new1", rid, edge)
    assert not bound_msgs(verdict(world, ok, S.FakeTok()), "new1", rid)
    sdoc, _, ids, _, _, _ = ctx(world)
    by = MS.rows_of(ok["new1"])[1]
    assert MS.exact_hi(sdoc, ids, by)[rid][0] < edge                          # the prompt-only bound: the defect
    bad = S.deep(records)
    set_boundary(world, bad, "new1", rid, edge + 1)
    v = verdict(world, bad, S.FakeTok())
    assert bound_msgs(v, "new1", rid) and v["checks"]["expectations_new1"]["verdict"] == "FAIL"


def test_stale_kv_past_the_edit_point_still_fails_with_the_history_bound(world, records):
    """edit/E/t3 edits turn 1 before any reply: its bound stays at the edit point (+ HI_SLACK) with the history renderings;
    one past it FAILs."""
    sdoc, ssha, ids, isha, proof, psha = ctx(world)
    by = MS.rows_of(records["new1"])[1]
    hist = MS.history_renderings(sdoc, ids, by, S.FakeTok(), sdoc.get("template_kwargs"))
    hi = MS.exact_hi(sdoc, ids, by, hist)["edit/E/t3"][0]
    assert hi == MS.exact_hi(sdoc, ids, by)["edit/E/t3"][0]                    # nothing extends past the edit point
    ok = S.deep(records)
    set_boundary(world, ok, "new1", "edit/E/t3", hi)
    for r in rows(ok["new1"], "edit/E/t3"):
        r["route"]["route"] = "live"
    assert verdict(world, ok, S.FakeTok())["checks"]["expectations_new1"]["verdict"] == "PASS"
    bad = S.deep(records)
    set_boundary(world, bad, "new1", "edit/E/t3", hi + 1)
    for r in rows(bad["new1"], "edit/E/t3"):
        r["route"]["route"] = "live"
    assert verdict(world, bad, S.FakeTok())["checks"]["expectations_new1"]["verdict"] == "FAIL"


def test_cmd_compare_uses_the_tokenizer_factory(world, records, tmp_path):
    paths = {arm: S.dump(tmp_path / f"{arm}.json", rec) for arm, rec in records.items()}
    a = argparse.Namespace(schedule=str(world["schedule"]), proof=str(world["proof"]), out=str(tmp_path / "v.json"),
                           tokenizer_factory="bench.tests.m87_s1_impl_support:fake_tok",
                           **{arm: str(p) for arm, p in paths.items()})
    assert MS.cmd_compare(a, source_reader=world["source_reader"]) == MS.EXIT_PASS
    assert json.loads((tmp_path / "v.json").read_text())["exact_bound"]["history_rendering"] is True


# ================================================================================ 1. V's real template (local HF cache)
@pytest.fixture(scope="module")
def real_tok():
    try:
        from transformers import AutoTokenizer
    except ImportError as e:
        pytest.skip(f"transformers unavailable: {e}")
    try:
        return AutoTokenizer.from_pretrained(MS.W.TOKENIZER, local_files_only=True)
    except (OSError, ValueError) as e:
        pytest.skip(f"V's tokenizer is not in the local HF cache: {type(e).__name__}: {e}")


def test_real_template_history_rendering_is_the_continuations_prefix(real_tok):
    """V's template: the turn-1 prompt ends in the generation prompt `<think>\\n`, which renders differently once the
    reply follows as history -- the continuation never holds the turn-1 prompt whole; it holds the history rendering
    whole. The bound is therefore len(history) + HI_SLACK, past the prompt-only bound."""
    tkw = MS.served_template_kwargs({"generation_defaults": {"reasoning_effort": "medium", "enable_thinking": True}})
    m1 = [{"role": "user", "content": "Here is some code:\n\ndef f(x):\n    return x + 1\n\nIn one sentence: what does "
                                      "this code do?"}]
    reply = {"content": "It returns its argument plus one, a small increment helper used by callers.", "reasoning": "r",
             "tool_calls": []}
    t1 = MS.templated_ids(real_tok, m1, None, tkw)
    hist = MS.templated_ids(real_tok, m1 + [MS.carried_message(reply)], None, tkw, add_generation_prompt=False)
    t2 = MS.templated_ids(real_tok, m1 + [MS.carried_message(reply), {"role": "user", "content": MS.T2_USER}], None, tkw)
    assert MS.lcp(t1, t2) < len(t1)                                     # the generation prompt is not history
    assert MS.lcp(hist, t2) == len(hist) > len(t1)
    sdoc = {"requests": [{"id": "t1", "case": "c", "fixed_len": len(t1)}, {"id": "t2", "case": "c", "fixed_len": len(t2)}]}
    rows_ = {k: {"id": k, "prompt_ids_tail": [], "identity": {"completion_tokens": 30}} for k in ("t1", "t2")}
    ids = {"t1": t1, "t2": t2}
    assert MS.exact_hi(sdoc, ids, rows_)["t2"][0] == MS.lcp(t1, t2) + MS.HI_SLACK
    assert MS.exact_hi(sdoc, ids, rows_, {"t1": hist})["t2"][0] == len(hist) + MS.HI_SLACK


# ======================================================================================= 2. I3: media-free chats
WINDOW, TARGET, TOL = 20_000, 2000, 200


def code_corpus(n_chars: int, seed: int = 7) -> str:
    rng = random.Random(seed)
    out, k = [], 0
    while sum(map(len, out)) < n_chars:
        k += 1
        out.append(f"def fn_{k}(a, b):\n    # step {rng.randint(0, 10 ** 6)}\n    return a * {rng.randint(1, 99)} + b\n\n")
    return "".join(out)[:n_chars]


def first_draw(seed: int, n_text: int) -> int:
    return random.Random(seed).randint(0, n_text - WINDOW - 1)


def s35_doc(tok, text: str, sha: str) -> dict:
    """An S35-P2 capacity roster (registered layout) whose session B body holds a literal media placeholder."""
    sized, reqs, bodies = {}, [], {}
    for i, s in enumerate("AB"):
        off = 1000 + i * 30_000
        n, t1 = s34.size_prompt(tok, text[off: off + WINDOW], TARGET, TOL)
        sized[s] = {"seed": 3501 + i, "offset": off, "chars": n, "t1_tokens": t1}
    for i, w in enumerate(s34.capacity_layout()):
        if w["fixture"] == "warmup":
            msgs = [{"role": "user", "content": "Say OK."}]
        else:
            s = w["fixture"][-1]
            code = text[sized[s]["offset"]: sized[s]["offset"] + sized[s]["chars"]]
            m1 = s34.cap_messages(code if s == "A" else "<|image_pad|>" + code)
            msgs = m1 if w["turn"] == 1 else s34.cap_turn2(m1)
        b = s34.body(msgs, max_tokens=32 if w["fixture"] == "warmup" else s34.MAX_TOKENS)
        bsha = MS.sha256_bytes(MS.canon(b))
        bodies[bsha] = b
        reqs.append({"id": s34.request_id(w), "order": i, **{k: w[k] for k in ("phase", "fixture", "kind", "role", "turn",
                                                                                "idle_before_s")},
                     "headers": {s34.SESSION_HEADER: w["session"]}, "stream": False, "body_sha256": bsha,
                     "frozen_prompt_tokens": s34.chat_tokens(tok, msgs)})
    doc = {"schema": MS.SCHEMA_S35_CAPACITY, "params": {"target_tokens": TARGET, "tolerance_tokens": TOL,
                                                       "window_chars": WINDOW},
           "corpus": {"commit": "c0ffee", "sha256": sha, "chars": len(text)}, "sized": sized, "requests": reqs,
           "bodies": bodies}
    assert not s34.capacity_roster_problems(doc)
    return doc


def plant(text: str, at: int, s: str) -> str:
    return text[:at] + s + text[at + len(s):]


def freeze_cap(monkeypatch, tmp_path, tok, text, v_config, name="cap.json"):
    sha = MS.sha256_bytes(text.encode())
    monkeypatch.setattr(s34, "corpus_text", lambda root, commit: (text, {"sha256": sha, "commit": commit,
                                                                           "chars": len(text)}))
    s35 = s35_doc(tok, text, sha)
    # fix round 8 (v0.2.6): the roster is bound to S35-P2's registered shape; this small stand-in roster is registered
    # for the test (`test_m87_s1_impl_v026.py` pins the real constants to the committed S35 record)
    monkeypatch.setattr(MS, "S35_REGISTERED", {"target_tokens": TARGET, "tolerance_tokens": TOL, "window_chars": WINDOW,
                                               "roster_sha256": s35.get("roster_sha256")})
    sp = S.dump(tmp_path / "s35.json", s35)
    out = tmp_path / name
    a = argparse.Namespace(s35=str(sp), out=str(out), repo=str(tmp_path), tokenizer_factory=None)
    rc = MS.cmd_freeze_capacity(a, tokenizer=tok, v_config=v_config, entry=ENTRY)
    return rc, out, s35, a


ENTRY = {"generation_defaults": {"reasoning_effort": "medium", "enable_thinking": True}}   # V's deployed defaults (shape)
TKW = MS.served_template_kwargs(ENTRY)


MARK = "¤"                                   # FakeTok: one char = one token; this char's id is the fake media id
FAKE_CFG = {"image_token_id": ord(MARK), "video_token_id": ord("¥")}


def test_freeze_capacity_builds_fresh_media_free_chats_with_s35_sizes_and_headers(monkeypatch, tmp_path):
    tok = S.FakeTok()
    text = code_corpus(400_000)
    a_first = first_draw(MS.CAP_WINDOW_SEEDS["A"], len(text))
    text = plant(text, a_first + 50, MARK)                        # chat A's first draw holds a media placeholder
    rc, out, s35, a = freeze_cap(monkeypatch, tmp_path, tok, text, FAKE_CFG)
    assert rc == MS.EXIT_PASS
    doc = json.loads(out.read_text())
    assert MS.capacity_doc_problems(doc) == []
    by = {r["id"]: r for r in doc["requests"]}
    s35_by = {r["id"]: r for r in s35["requests"]}
    # S35's bodies are not replayed (B's holds a placeholder): fresh windows, the warm-up kept
    for chat in "AB":
        for turn in (1, 2):
            assert by[f"capacity/two/{chat}/t{turn}"]["body_sha256"] != s35_by[MS.S35_IDS[(chat, turn)]]["body_sha256"]
            assert by[f"capacity/two/{chat}/t{turn}"]["headers"] == s35_by[MS.S35_IDS[(chat, turn)]]["headers"]
    assert by["capacity/two/warmup/t1"]["body_sha256"] == s35_by[MS.S35_IDS[("warmup", 1)]]["body_sha256"]
    # S35's sizes and structure
    for chat in "ABC":
        t1 = doc["bodies"][by[f"capacity/{'three' if chat == 'C' else 'two'}/{chat}/t1"]["body_sha256"]]
        t2 = doc["bodies"][by[f"capacity/{'three' if chat == 'C' else 'two'}/{chat}/t2"]["body_sha256"]]
        assert t1 == s34.body(t1["messages"]) and t2["messages"] == s34.cap_turn2(t1["messages"])
        assert TARGET - TOL <= doc["windows"][chat]["t1_tokens"] <= TARGET
    # the refused window is recorded, the next disjoint one taken
    assert doc["refused_windows"][0]["chat"] == "A" and doc["refused_windows"][0]["offset"] == a_first
    assert doc["refused_windows"][0]["media_tokens"] == {"image_token_id": 1}
    assert doc["windows"]["A"]["draw"] > 0
    spans = sorted((w["offset"], w["offset"] + w["chars"]) for w in doc["windows"].values())
    assert all(spans[i][1] <= spans[i + 1][0] for i in range(len(spans) - 1))
    # every frozen chat media-free, recorded
    mc = doc["media_check"]
    assert mc["media_free"] is True and mc["token_ids"] == FAKE_CFG and set(mc["requests"]) == set(by)
    assert doc["template_kwargs"] == TKW and MS.capacity_doc_problems(doc, TKW) == []
    for rid, r in by.items():
        ids_ = MS.cap_chat_ids(tok, doc["bodies"][r["body_sha256"]]["messages"], TKW)   # v0.2.5: the deployed rendering
        assert not MS.media_hits(ids_, FAKE_CFG) and mc["requests"][rid]["tokens"] == len(ids_) == r["frozen_prompt_tokens"]
    assert by["capacity/three/A/t3"]["frozen_prompt_tokens"] > by["capacity/two/A/t2"]["frozen_prompt_tokens"]
    assert MS.cmd_freeze_capacity(a, tokenizer=tok, v_config=FAKE_CFG, entry=ENTRY) == MS.EXIT_REFUSED   # never overwritten


def test_freeze_capacity_refuses_without_media_ids_or_a_media_free_window(monkeypatch, tmp_path):
    tok = S.FakeTok()
    text = code_corpus(400_000)
    rc, out, _, _ = freeze_cap(monkeypatch, tmp_path, tok, text, {"vocab_size": 10})
    assert rc == MS.EXIT_REFUSED and not out.exists()
    dense = "".join(c + (MARK if i % 500 == 0 else "") for i, c in enumerate(code_corpus(400_000)))[:400_000]
    sub = tmp_path / "dense"
    sub.mkdir()
    rc, out, _, _ = freeze_cap(monkeypatch, sub, tok, dense, FAKE_CFG)        # every window holds a placeholder
    assert rc == MS.EXIT_REFUSED and not out.exists()


def test_media_token_ids_read_v_config_keys():
    cfg = {"image_token_id": 248056, "video_token_id": 248057, "vision_start_token_id": 248053,
           "vision_end_token_id": 248054, "pad_token_id": 248044, "text_config": {"audio_token_id": 5}}
    assert MS.media_token_ids(cfg) == {"image_token_id": 248056, "video_token_id": 248057,
                                       "vision_start_token_id": 248053, "vision_end_token_id": 248054, "audio_token_id": 5}


@pytest.fixture(scope="module")
def v_config():
    try:
        cfg, _ = MS._v_config(None)
    except MS.Refused as e:
        pytest.skip(f"V's config.json is not readable: {e}")
    return cfg


def test_real_tokenizer_refuses_a_window_with_image_pad_and_freezes_media_free_chats(monkeypatch, tmp_path, real_tok,
                                                                                     v_config):
    """V's tokenizer encodes the literal `<|image_pad|>` as its special token (V's config `image_token_id`): the window
    holding it is refused; every frozen chat's real ids are media-free."""
    media = MS.media_token_ids(v_config)
    assert media.get("image_token_id") in real_tok.encode("<|image_pad|>", add_special_tokens=False)
    text = code_corpus(400_000)
    a_first = first_draw(MS.CAP_WINDOW_SEEDS["A"], len(text))
    text = plant(text, a_first + 100, "<|image_pad|>")
    rc, out, _, _ = freeze_cap(monkeypatch, tmp_path, real_tok, text, v_config)
    assert rc == MS.EXIT_PASS
    doc = json.loads(out.read_text())
    assert doc["refused_windows"] and doc["refused_windows"][0]["chat"] == "A"
    assert doc["refused_windows"][0]["media_tokens"].get("image_token_id", 0) >= 1
    for r in doc["requests"]:
        ids_ = MS.cap_chat_ids(real_tok, doc["bodies"][r["body_sha256"]]["messages"], TKW)
        assert not MS.media_hits(ids_, media), r["id"]
    assert doc["media_check"]["media_free"] is True and doc["media_check"]["token_ids"] == media
