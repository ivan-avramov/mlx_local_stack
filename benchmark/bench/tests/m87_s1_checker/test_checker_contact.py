"""Checker tests, delivery 10: the four contact fixes (L43 argv, L44 memory join, L46 media-free freeze, L47 cancel cleanup),
probed on the committed S41 records (skipped with the reason when absent) and on the instrument's pure functions."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from bench import m87_s1_served as MS

S41 = Path(__file__).resolve().parents[3] / "results" / "m87" / "s1" / "s41"


def load(name):
    p = S41 / name
    if not p.is_file():
        pytest.skip(f"{name} is not in this copy")
    return json.loads(p.read_text())


def arm_rows(arm):
    return [r for p in load(f"i2-{arm}.json")["processes"] for r in p["rows"]]


# ---- records: L44 (memory join) and L47 (cancel acknowledgement)
@pytest.mark.parametrize("arm", ["new1", "new2", "new4"])
def test_every_new_arm_row_is_joined_from_stderr_by_id(arm):
    rows = arm_rows(arm)
    assert rows
    for r in rows:
        if r["kind"] == "cancel":
            assert r["apc_memory_source"] in ("terminal", "stderr"), r["id"]
        else:
            assert r["apc_memory_source"] == "stderr" and isinstance(r["apc_memory"], dict), (r["id"], r["apc_memory_source"])
        assert r.get("response_id") or r["kind"] == "cancel"
        assert r["telemetry_problems"] in ([], None), (r["id"], r["telemetry_problems"])


@pytest.mark.parametrize("arm", ["old", "new1", "new2", "new4"])
def test_every_cancel_row_carries_the_workers_acknowledgement(arm):
    cancels = [r for r in arm_rows(arm) if r["kind"] == "cancel"]
    assert len(cancels) == 2                                   # two processes
    for r in cancels:
        c = r["cancel"]
        late = bool(c.get("finish_seen") or c.get("done_seen"))
        ack = c.get("cancellation_consumed")
        assert late or (isinstance(ack, dict) and ack.get("request_id") == c["response_id"]), (arm, r["id"], c)
        assert c["cleanup"]["in_flight"] == 0
        assert c["cleanup"].get("cancellation_consumed_lines", 0) == (1 if ack else 0)


# ---- records: L46 (media-free schedule)
def test_the_committed_schedule_is_media_free_and_valid():
    s = load("i2-schedule.json")
    mc = s["media_check"]
    assert mc["media_free"] is True and set(mc["requests"]) == {r["id"] for r in s["requests"]}
    # the recorded ids are V's config's (image / video / vision start / end), not an empty or arbitrary set
    assert mc["token_ids"] == {"image_token_id": 248056, "video_token_id": 248057, "vision_start_token_id": 248053,
                               "vision_end_token_id": 248054}
    gz = S41 / "i2-schedule.json.ids.json.gz"
    ids = json.loads(gzip.decompress(gz.read_bytes())) if gz.is_file() else None
    assert MS.schedule_problems(s, ids.get("ids") if isinstance(ids, dict) and "ids" in ids else ids) == []
    media = set(mc["token_ids"].values())
    for rid, v in (ids.get("ids") if isinstance(ids, dict) and "ids" in ids else ids or {}).items():
        if isinstance(v, list):
            assert not media & set(v), rid
    for r in s["requests"]:                                      # and no literal placeholder in a frozen body
        txt = json.dumps(r["body"])
        for lit in ("<|image_pad|>", "<|video_pad|>", "<|vision_start|>", "<|vision_end|>"):
            assert lit not in txt, (r["id"], lit)


# ---- L46: a schedule without / with a forged media check is refused (library)
def test_a_schedule_without_the_media_proof_is_refused():
    s = load("i2-schedule.json")
    bad = json.loads(json.dumps(s))
    bad.pop("media_check")
    assert MS.schedule_problems(bad)
    bad = json.loads(json.dumps(s))
    bad["media_check"]["media_free"] = False
    assert MS.schedule_problems(bad)
    bad = json.loads(json.dumps(s))
    bad["media_check"]["requests"][bad["requests"][0]["id"]]["media_tokens"] = 1
    assert MS.schedule_problems(bad)
    bad = json.loads(json.dumps(s))
    bad["media_check"]["requests"].pop(bad["requests"][0]["id"])
    assert MS.schedule_problems(bad)


def test_frozen_ids_holding_a_recorded_media_id_are_refused():
    s = load("i2-schedule.json")
    gz = S41 / "i2-schedule.json.ids.json.gz"
    if not gz.is_file():
        pytest.skip("ids sidecar absent")
    raw = json.loads(gzip.decompress(gz.read_bytes()))
    ids = raw.get("ids") if isinstance(raw, dict) and "ids" in raw else raw
    rid = s["requests"][0]["id"]
    bad = dict(ids)
    bad[rid] = list(ids[rid]) + [248056]
    assert any("media" in x for x in MS.schedule_media_problems(s, bad))


# [documented] the proof is self-declared: recorded media ids that are NOT V's config's (here an unrelated id) are accepted, and
# the real media id in a frozen body then goes unseen. The guard cannot know V's config at run / compare time.
def test_self_declared_media_ids_are_not_checked_against_vs_config():
    s = json.loads(json.dumps(load("i2-schedule.json")))
    s["media_check"]["token_ids"] = {"image_token_id": 10_000_000}
    gz = S41 / "i2-schedule.json.ids.json.gz"
    if not gz.is_file():
        pytest.skip("ids sidecar absent")
    raw = json.loads(gzip.decompress(gz.read_bytes()))
    ids = raw.get("ids") if isinstance(raw, dict) and "ids" in raw else raw
    rid = s["requests"][0]["id"]
    bad = dict(ids)
    bad[rid] = list(ids[rid]) + [248056]
    assert MS.schedule_media_problems(s, bad) == []        # accepted: documented limit


# ---- L43 argv
def argv_for(wt):
    return [f"{wt}/.venv/bin/python", "-m", "mlx_vlm.server", "--model", "m", "--port", "1"]


def test_the_shebang_form_with_the_arm_venv_interpreter_is_accepted(tmp_path):
    wt = tmp_path / "arm"
    (wt / ".venv" / "bin").mkdir(parents=True)
    exp = [f"{wt}/.venv/bin/mlx-vlm-server", "--model", "m", "--port", "1"]
    assert MS.worker_argv_problems([f"{wt}/.venv/bin/python", *exp], exp, wt) == []
    assert MS.worker_argv_problems([f"{wt}/.venv/bin/python3.12", *exp], exp, wt) == []


@pytest.mark.parametrize("first", ["/usr/bin/python3", "/opt/homebrew/bin/python3", "{other}/.venv/bin/python",
                                   "{wt}/.venv/bin/python-evil", "{wt}/.venv-bench/bin/python", "{wt}/.venv/bin/sh",
                                   "python"])
def test_a_foreign_interpreter_before_the_script_is_refused(tmp_path, first):
    wt, other = tmp_path / "arm", tmp_path / "other"
    (wt / ".venv" / "bin").mkdir(parents=True)
    (other / ".venv" / "bin").mkdir(parents=True)
    exp = [f"{wt}/.venv/bin/mlx-vlm-server", "--model", "m", "--port", "1"]
    f = first.format(wt=wt, other=other)
    assert MS.worker_argv_problems([f, *exp], exp, wt)


def test_an_extra_interpreter_does_not_excuse_a_differing_flag(tmp_path):
    wt = tmp_path / "arm"
    (wt / ".venv" / "bin").mkdir(parents=True)
    exp = [f"{wt}/.venv/bin/mlx-vlm-server", "--model", "m", "--port", "1"]
    got = [f"{wt}/.venv/bin/python", exp[0], "--model", "m", "--port", "2"]
    assert MS.worker_argv_problems(got, exp, wt)


# ---- L44 / L47 through the candidate's fake worker (its fixtures and runner helper are imported)
from bench.tests.test_m87_s1_impl_v026 import run_arm_with, aborted  # noqa: E402
from bench.tests.test_m87_s1_impl_v027 import world  # noqa: E402,F401


def cancel_index(world):
    return [r["kind"] for r in world["schedule_doc"]["requests"]].index("cancel")


@pytest.mark.parametrize("arm", ["old", "new1"])
def test_the_retry_is_never_sent_while_the_cancel_acknowledgement_is_missing(world, tmp_path, arm):
    rc, out, live = run_arm_with(world, arm, tmp_path / arm, cancel_line_delay=None)      # the worker never acknowledges
    assert rc == MS.EXIT_ABORT
    a = aborted(out)
    assert "did not clean up" in json.dumps(a) or "cancel" in json.dumps(a)
    # the run stopped at the cancel: the worker served the requests up to and including it, never the retry
    assert live.requests == cancel_index(world) + 1, (live.requests, cancel_index(world))


@pytest.mark.parametrize("arm", ["old", "new1"])
def test_a_duplicated_acknowledgement_aborts(world, tmp_path, arm):
    rc, out, _ = run_arm_with(world, arm, tmp_path / arm, cancel_line_dup=True)
    assert rc == MS.EXIT_ABORT and "duplicated" in json.dumps(aborted(out))


def test_a_clean_run_carries_the_acknowledgement_before_the_retry(world, tmp_path):
    rc, out, live = run_arm_with(world, "new1", tmp_path / "ok")
    assert rc == MS.EXIT_PASS
    rec = json.loads(out.read_text())
    cancels = [r for p in rec["processes"] for r in p["rows"] if r["kind"] == "cancel"]
    assert cancels and all(r["cancel"]["cancellation_consumed"] for r in cancels)
    assert live.cancel_line_raced is False


def test_a_memory_report_missing_from_stderr_is_never_joined_from_metrics_alone(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "nm", no_memory_line_at=3)
    # `run` records the row with its telemetry problem (it is the compare / gate that refuses to judge it): the row must carry
    # no report (never latest's alone) and a telemetry problem that makes `telemetry_ok` false
    if rc == MS.EXIT_ABORT:
        return
    rec = json.loads(out.read_text())
    bad = [r for p in rec["processes"] for r in p["rows"] if r["kind"] != "cancel" and r["apc_memory_source"] != "stderr"]
    assert bad, "the dropped stderr line left every row joined"
    for r in bad:
        assert not isinstance(r["apc_memory"], dict) and r["telemetry_problems"] and not MS.telemetry_ok("new1", r), r["id"]


def test_a_metrics_report_that_contradicts_stderr_aborts(world, tmp_path):
    rc, out, _ = run_arm_with(world, "new1", tmp_path / "ct", latest_memory_differs_at=3)
    assert rc == MS.EXIT_ABORT and "contradicts" in json.dumps(aborted(out))


# ---- L47 pure parser
def test_the_cancel_acknowledgement_is_matched_by_id_and_exactly():
    text = ("SABLE_APC request=r1 cancellation_consumed=1 stage=prefill emitted_tokens=0\n"
            "SABLE_APC request=r2 cancellation_consumed=1 stage=decode emitted_tokens=12\n"
            "SABLE_APC request=r3 cancellation_consumed=0 stage=decode emitted_tokens=1\n")
    got = MS.parse_cancellations(text)
    assert set(got) == {"r1", "r2"} and got["r2"] == [{"stage": "decode", "emitted_tokens": 12}]
