"""M87 stage 3 D 3: the tg1 chain's `--cache apc|shipped` (ChainOps tripwires, the registry entry, the worker, the pool reset,
the out-root families) on fake ps / HTTP. Every check has its known failing case here."""
import json
from pathlib import Path

import pytest

from bench import chain_ops as co
from bench import m87_s2_served
from bench.tests.test_chain_ops import Sh, _own_router_ops, _worker_ps

PICK1 = co.PICK1
KEYS = {"apc_max_hot": 2, "apc_memory_limit_gb": 45}
APC_TEXT = " ".join(f"{k}={v}" for k, v in co.APC_ENV.items())


def _registry(tmp_path, keys=None):
    entry = {"name": PICK1, "hf_path": f"caslca/{PICK1}", **(keys or {})}
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "main_models.yaml"
    path.write_text(json.dumps({"mlx_port": 8091, "models": [entry]}))      # JSON is YAML
    return path


def _ops(tmp_path, cache, keys=None, env_source=None):
    reg = _registry(tmp_path, keys)
    log = co.RunLog(tmp_path / "RUNLOG.md", out=lambda s: None)
    sh = Sh(tmp_path)
    sh.env = f"/usr/bin/mlx-serve start MLX_SERVE_CONFIG={reg} MLX_VLM_CACHE_SESSION_MAX=1 HOME=/x" + (
        f" {APC_TEXT}" if cache == "apc" else "")
    o = co.ChainOps(tmp_path, tmp_path, reg, log, sh=sh, http=lambda *a, **k: b"{}", sleep=lambda s: None,
                    create_time=lambda pid: 1234.5, killpg=lambda *a: None, registry=reg, cache=cache,
                    env_source={"HOME": "/h", "APC_ENABLED": "0", "APC_BLOCK_SIZE": "64"} if env_source is None else env_source)
    o._sh = sh
    o.worker_metrics = lambda: _metrics()           # never the real worker port: every test sets its own metrics
    return o


def _metrics(max_hot=2, gb=45, enabled=True, in_flight=0, hits=0, restored=0):
    return {"summary": {"in_flight": in_flight},
            "server": {"apc": {"enabled": enabled, "exact_hits": hits, "restored_tokens": restored,
                               "serial": {"max_hot": max_hot, "memory_limit_bytes": int(gb * (1 << 30))}}}}


def _apc_ops_with_log(tmp_path):
    o = _ops(tmp_path, "apc", KEYS)
    _own_router_ops(o, tmp_path)
    o.start_router()
    log = o.apc_log_path(PICK1)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes(b"SABLE_APC request=gate1 route=live restored_tokens=900 prefill_tokens=10\n")   # the A4 gate's
    return o, log


def test_the_apc_environment_is_the_stage_2_one_and_env_base_carries_exactly_it(tmp_path):
    assert co.APC_ENV == m87_s2_served.APC_ENV
    apc = _ops(tmp_path / "a", "apc").env_base()
    assert {k: v for k, v in apc.items() if co.is_apc_var(k)} == co.APC_ENV          # APC_BLOCK_SIZE from the shell is dropped
    shipped = _ops(tmp_path / "s", "shipped").env_base()
    assert "APC_ENABLED" not in shipped and shipped["APC_BLOCK_SIZE"] == "64"        # shipped: exactly today's rule


@pytest.mark.parametrize("cache,text,frag", [
    ("apc", "", "APC environment"),                                                   # an arm that would run without APC
    ("apc", APC_TEXT.replace("APC_DISK_ENABLED=0", "APC_DISK_ENABLED=1"), "APC_DISK_ENABLED"),
    ("apc", APC_TEXT + " APC_BLOCK_SIZE=64", "APC_BLOCK_SIZE"),
    ("shipped", "APC_ENABLED=1", "APC_ENABLED present"),                              # a shipped arm that ran with it
])
def test_env_tripwires_refuse_a_wrong_cache_environment(tmp_path, cache, text, frag):
    base = f"mlx-serve MLX_SERVE_CONFIG=/r.yaml MLX_VLM_CACHE_SESSION_MAX=1 {text}"
    assert any(frag in p for p in co.env_tripwires(base, "/r.yaml", cache))
    good = f"mlx-serve MLX_SERVE_CONFIG=/r.yaml MLX_VLM_CACHE_SESSION_MAX=1 {APC_TEXT if cache == 'apc' else ''}"
    assert co.env_tripwires(good, "/r.yaml", cache) == []


def test_the_served_entry_must_carry_the_two_keys_on_apc_and_neither_on_shipped(tmp_path):
    co.require_served_entries(_registry(tmp_path, KEYS), [PICK1], "off", cache="apc")
    with pytest.raises(co.ChainAbort, match="apc_memory_limit_gb"):
        co.require_served_entries(_registry(tmp_path, {"apc_max_hot": 2}), [PICK1], "off", cache="apc")
    with pytest.raises(co.ChainAbort, match="apc_max_hot"):
        co.require_served_entries(_registry(tmp_path, KEYS), [PICK1], "off")
    co.require_served_entries(_registry(tmp_path), [PICK1], "off")


@pytest.mark.parametrize("argv,metrics,frag", [
    ("--apc-max-hot 2 --apc-memory-limit-gb 45", _metrics(), None),
    ("--apc-memory-limit-gb 45", _metrics(), "--apc-max-hot"),
    ("--apc-max-hot 2 --apc-memory-limit-gb 45", _metrics(enabled=False), "serial APC pool"),
    ("--apc-max-hot 2 --apc-memory-limit-gb 45", _metrics(max_hot=1), "max_hot"),
    ("--apc-max-hot 2 --apc-memory-limit-gb 45", None, "unreadable"),
])
def test_an_apc_worker_must_show_the_registry_setting_in_its_argv_and_its_own_metrics(tmp_path, argv, metrics, frag):
    o = _ops(tmp_path, "apc", KEYS)
    _own_router_ops(o, tmp_path)
    o.start_router()
    o._sh.ps = _worker_ps(PICK1, argv)
    o.worker_metrics = lambda: metrics
    if frag is None:
        assert o.load(PICK1)["pid"] == 501
    else:
        with pytest.raises(co.ChainAbort, match=frag):
            o.load(PICK1)


def test_a_shipped_worker_with_an_apc_flag_is_refused(tmp_path):
    o = _ops(tmp_path, "shipped")
    _own_router_ops(o, tmp_path)
    o.start_router()
    o._sh.ps = _worker_ps(PICK1, "--apc-max-hot 2")
    with pytest.raises(co.ChainAbort, match="--apc-max-hot"):
        o.load(PICK1)


@pytest.mark.parametrize("answer,frag", [
    (b'{"enabled": true, "status": "cleared"}', None),
    (b'{"enabled": false, "status": "cleared"}', "not cleared"),
    (b"not json", "not cleared"),
    (OSError("connection refused"), "transport"),
])
def test_the_pool_reset_must_answer_cleared_and_a_transport_error_aborts(tmp_path, answer, frag):
    o, _ = _apc_ops_with_log(tmp_path)
    sent = []

    def post(path, body, timeout):
        sent.append(path)
        if isinstance(answer, BaseException):
            raise answer
        return answer
    o.worker_post = post
    if frag is None:
        r = o.apc_reset(PICK1)
        assert (r["enabled"], r["status"], sent) == (True, "cleared", ["/v1/cache/reset"])
    else:
        with pytest.raises(co.ChainAbort, match=frag):
            o.apc_reset(PICK1)
    shipped = _ops(tmp_path / "s", "shipped")
    with pytest.raises(co.ChainAbort, match="shipped"):
        shipped.apc_reset(PICK1)


@pytest.mark.parametrize("cache,fact,frag", [
    ("apc", dict(apc_enabled="1", fp={"apc": {"router": "1", "worker": "1"}, "entry": KEYS,
                                      "flags": {"--apc-max-hot": "2", "--apc-memory-limit-gb": "45"}}), None),
    ("apc", dict(apc_enabled="0", fp={"apc": {"router": "1", "worker": "0"}, "entry": KEYS,
                                      "flags": {"--apc-max-hot": "2", "--apc-memory-limit-gb": "45"}}), "APC off"),
    ("apc", dict(apc_enabled="1", fp={"apc": {"router": "1", "worker": "1"}, "entry": {}, "flags": {}}), "apc_max_hot"),
    ("shipped", dict(apc_enabled="1", fp={"apc": {"router": "1", "worker": "1"}}), "ran with APC"),
    ("shipped", dict(apc_enabled=None, fp={}), None),                     # lenient: no recorded fact says APC is on
])
def test_the_recorded_cache_facts_of_a_manifest(cache, fact, frag):
    got = co.cache_fact_problems(cache, fact["apc_enabled"], fact["fp"], strict=False)
    assert (got == []) if frag is None else any(frag in p for p in got)
    if cache == "shipped" and frag is None:
        assert co.cache_fact_problems(cache, None, {}, strict=True)        # strict (compare / check): a missing fact refuses


def test_the_cli_keeps_the_caches_in_their_own_out_roots_and_refuses_apc_with_p426(tmp_path, capsys):
    from bench.tests.test_c147_chain_runner import R
    wd = tmp_path / "wd"
    base = ["chain", "s1", "--probe-code-sha", "9" * 64, "--models", PICK1, "--predictor", "mtp"]
    assert R.resolve_out_root(R.parse_args(base + ["--cache", "apc"]), wd) == wd / "m63-apc"
    assert R.resolve_out_root(R.parse_args(base + ["--cache", "apc", "--smoke"]), wd) == wd / "m63-apc-smoke"
    assert R.resolve_out_root(R.parse_args(base), wd) == wd / "m63"                     # shipped: as before
    with pytest.raises(R.Refused, match="cache apc"):
        R.resolve_out_root(R.parse_args(base + ["--cache", "apc", "--out-root", str(wd / "m63" / "x")]), wd)
    with pytest.raises(R.Refused, match="cache shipped"):
        R.resolve_out_root(R.parse_args(base + ["--out-root", str(wd / "m63-apc")]), wd)
    apc, shipped = R.tg1_config(R.parse_args(base + ["--cache", "apc"])), R.tg1_config(R.parse_args(base))
    assert (apc.schedule["params"]["cache"], apc.out_root_family) == ("apc", "m63-apc")
    assert "cache" not in shipped.schedule["params"] and apc.sha256() != shipped.sha256()
    with pytest.raises(SystemExit):
        R.parse_args(base + ["--cache", "apc", "--p426"])
    assert "--cache apc is for the plain tg1 chain" in capsys.readouterr().err


def test_the_pool_is_emptied_only_after_the_worker_reports_nothing_in_flight(tmp_path):
    """F3: a request of the previous item still queued would store into the emptied pool. Bounded wait, then abort."""
    o, _ = _apc_ops_with_log(tmp_path)
    sent, seen = [], iter([None, _metrics(in_flight=1), _metrics(in_flight=0), _metrics(hits=3, restored=500)])
    o.worker_post = lambda path, body, timeout: sent.append(path) or b'{"enabled": true, "status": "cleared"}'
    o.worker_metrics = lambda: next(seen)
    r = o.apc_reset(PICK1)
    assert sent == ["/v1/cache/reset"] and r["in_flight_polls"] == 3
    assert r["counters_after_reset"] == {"exact_hits": 3, "restored_tokens": 500}
    o.worker_metrics = lambda: _metrics(in_flight=1)                 # never idle: no reset is sent
    sent.clear()
    with pytest.raises(co.ChainAbort, match="in_flight=1"):
        o.apc_reset(PICK1)
    assert sent == []
    o.worker_metrics = iter([_metrics()] + [None] * co.APC_METRICS_TRIES).__next__    # idle, then no counters
    with pytest.raises(co.ChainAbort, match="exact_hits"):
        o.apc_reset(PICK1)


def test_the_item_bracket_reads_the_counters_and_only_the_route_lines_after_the_reset(tmp_path):
    """F2 / Sol 13: the A4 gate's route line lies before the bracket; `live` moves no counter, so its line is the evidence."""
    o, log = _apc_ops_with_log(tmp_path)
    o.worker_post = lambda path, body, timeout: b'{"enabled": true, "status": "cleared"}'
    o.worker_metrics = lambda: _metrics(hits=3, restored=500)
    reset = o.apc_reset(PICK1)
    with open(log, "ab") as f:
        f.write(b"SABLE_APC request=r1 route=cold restored_tokens=0 prefill_tokens=4000\n"
                b"INFO unrelated\nSABLE_APC request=r2 route=live restored_tokens=4100 prefill_tokens=300\n")
    got = o.apc_after_item(PICK1, reset)
    assert got["routes"] == {"cold": 1, "live": 1} and got["route_restored_tokens"] == 4100
    assert got["delta"] == {"exact_hits": 0, "restored_tokens": 0} and got["log_window"]["start"] == reset["log_offset"]
    log.write_bytes(b"")                                               # the log shrank (a new worker): never a short window
    with pytest.raises(co.ChainAbort, match="unreadable"):
        o.apc_after_item(PICK1, reset)
    log.unlink()
    with pytest.raises(co.ChainAbort, match="worker log"):
        o.apc_reset(PICK1)


def test_the_shipped_arm_can_run_in_the_apc_arms_shape_and_is_unchanged_without_the_option(tmp_path, capsys):
    from bench.tests.test_c147_chain_runner import R
    base = ["chain", "s1", "--probe-code-sha", "9" * 64, "--models", PICK1, "--predictor", "mtp"]
    plain, one = R.parse_args(base), R.parse_args(base + ["--one-item-per-invocation"])
    assert not hasattr(plain, "one_item_per_invocation")
    assert "one_item_per_invocation" not in R.tg1_config(plain).schedule["params"]
    assert R.tg1_config(one).schedule["params"]["one_item_per_invocation"] is True
    assert R.tg1_config(R.parse_args(base + ["--cache", "apc"])).schedule["params"]["one_item_per_invocation"] is True
    with pytest.raises(SystemExit):
        R.parse_args(base + ["--one-item-per-invocation", "--p426"])
    assert "--one-item-per-invocation is for the plain tg1 chain" in capsys.readouterr().err
