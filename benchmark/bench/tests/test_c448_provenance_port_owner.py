"""C448 (3): the manifest's APC state and session-retention flag come from the stack's own processes — the router M50 verified
for this process (its environment captured at verification) and the worker listening on the registry's `mlx_port` that
descends from it — never from the first process whose argv merely mentions `mlx-serve` / `mlx_vlm.server`. Unresolved ->
"unknown", never a guess."""

from __future__ import annotations

import sys
import types

import pytest

from bench import provenance as P

ROUTER = ["/stack/.venv/bin/python", "/stack/.venv/bin/mlx-serve", "start"]
WORKER = ["/stack/.venv/bin/python", "-m", "mlx_vlm.server", "--model", "org/m", "--port", "8091"]
DECOY = ["git", "-C", "/stack", "update-index", "--cacheinfo", "160000,abc,src/mlx-serve"]
DECOY_W = ["grep", "-rn", "mlx_vlm.server", "--cache-session-retain-prompt-end", "off"]
DOC = {"mlx_port": 8091, "manager_port": 8000}


class _P:
    def __init__(self, pid, argv, env):
        self.pid, self.info, self._env = pid, {"pid": pid, "cmdline": argv}, env

    def environ(self):
        return dict(self._env)


@pytest.fixture
def host(monkeypatch):
    """A host where decoys come FIRST in any all-process walk; the worker carries the retention flag."""
    procs = {10: _P(10, DECOY, {"APC_ENABLED": "1"}), 11: _P(11, DECOY_W, {}),
             20: _P(20, ROUTER, {}), 21: _P(21, WORKER + ["--cache-session-retain-prompt-end", "on"], {})}
    fake = types.ModuleType("psutil")
    fake.process_iter = lambda attrs=None: iter(procs.values())
    monkeypatch.setitem(sys.modules, "psutil", fake)
    state = {"listeners": {8000: [20], 8091: [21]}, "procs": procs}

    def facts(pid):
        p = procs[pid]
        return {"pid": pid, "argv": list(p.info["cmdline"]), "cmdline": " ".join(p.info["cmdline"]), "cwd": "/stack",
                "env": dict(p._env), "env_error": None}

    monkeypatch.setattr(P, "_process_facts", facts)
    monkeypatch.setattr(P, "_port_listener_pids", lambda port: list(state["listeners"].get(port, [])))
    monkeypatch.setattr(P, "_ppid", lambda pid: {21: 20}.get(pid))
    monkeypatch.delenv("MLX_BENCH_APC", raising=False)
    # the router M50 verified at this process's entry (assert_served_config's cache): pid 20, APC absent
    monkeypatch.setattr(P, "_LAST_VERIFIED", {8000: {"pid": 20, "port": 8000, "_apc_env": {}}})
    return state


def _retention(doc=DOC):
    return P.session_retention_state(worker_lookup=lambda: P._worker_cmdline(doc=doc),
                                     worker_env_lookup=lambda: P._worker_env(doc=doc))


def test_apc_comes_from_the_verified_router_not_a_decoy(host):
    assert P.apc_state() == {"apc_enabled": "0", "source": "process"}


def test_apc_reports_the_verified_routers_setting(host, monkeypatch):
    monkeypatch.setattr(P, "_LAST_VERIFIED", {8000: {"pid": 20, "port": 8000, "_apc_env": {"APC_ENABLED": "1"}}})
    assert P.apc_state() == {"apc_enabled": "1", "source": "process"}


def test_apc_is_unknown_when_this_process_verified_no_router(host, monkeypatch):
    monkeypatch.setattr(P, "_LAST_VERIFIED", {})
    assert P.apc_state()["apc_enabled"] == "unknown"


def test_verification_caches_the_apc_setting_and_never_publishes_the_environment(monkeypatch, tmp_path):
    from bench import paths
    reg = tmp_path / "main_models.yaml"
    reg.write_text("models: []\n")
    monkeypatch.setattr(paths, "registry_path", lambda: reg)
    owner = {"pid": 20, "argv": ROUTER, "cmdline": " ".join(ROUTER), "cwd": str(tmp_path),
             "env": {"MLX_SERVE_CONFIG": str(reg), "APC_ENABLED": "1", "SECRET_TOKEN": "x"}}
    monkeypatch.setattr(P, "router_owner", lambda port: owner)
    block = P.assert_served_config("http://localhost:8000")
    assert "_apc_env" not in block and "SECRET_TOKEN" not in repr(block)
    assert P._LAST_VERIFIED[8000]["_apc_env"] == {"APC_ENABLED": "1"}      # only the APC key is cached
    published = P.router_block("http://localhost:8000")
    assert not any(k.startswith("_") for k in published) and published["pid"] == 20
    assert P.apc_state() == {"apc_enabled": "1", "source": "process"}


def test_retention_comes_from_the_worker_not_a_decoy(host):
    assert _retention() == {"session_retain_prompt_end": "on", "session_retain_source": "worker"}


def test_retention_is_unknown_when_no_worker_listens(host):
    host["listeners"].pop(8091)
    assert _retention()["session_retain_prompt_end"] == "unknown"


def test_an_orphan_worker_without_a_verified_router_is_not_read(host, monkeypatch):
    """Cold read R1: no router verified in this process, a stray `mlx_vlm.server` listens on mlx_port -> not the stack's."""
    monkeypatch.setattr(P, "_LAST_VERIFIED", {})
    assert P._worker_cmdline(doc=DOC) is None


def test_a_worker_that_does_not_descend_from_the_router_is_not_read(host, monkeypatch):
    monkeypatch.setattr(P, "_ppid", lambda pid: None)
    assert P._worker_cmdline(doc=DOC) is None


def test_a_non_worker_listening_on_the_worker_port_is_not_read(host):
    host["listeners"][8091] = [11]                       # the grep decoy squats mlx_port
    assert P._worker_cmdline(doc=DOC) is None


def test_a_flagless_worker_reports_its_own_environment_not_the_drivers_default(host, monkeypatch):
    """Cold read R3: the retention default is read in the WORKER's process; its environment decides, not the driver's."""
    host["procs"][21] = _P(21, WORKER, {"MLX_VLM_SESSION_RETAIN_PROMPT_END": "off"})
    assert _retention() == {"session_retain_prompt_end": "off", "session_retain_source": "worker-env"}


def test_the_runtime_block_reads_retention_through_the_served_registry_worker_port(host, tmp_path, monkeypatch):
    """The default lookup reads the served registry (`paths.registry_path()`, which M50 binds to the router's config)."""
    from bench import paths
    reg = tmp_path / "main_models.yaml"
    reg.write_text("mlx_port: 8091\nmanager_port: 8000\nmodels: []\n")
    monkeypatch.setattr(paths, "registry_path", lambda: reg)
    block = P._runtime_block(model=None)
    assert block["session_retain_prompt_end"] == "on" and block["session_retain_source"] == "worker"
    assert block["apc_enabled"] == "0" and block["apc_source"] == "process"


@pytest.mark.parametrize("value, expected", [("off", "off"), ("OFF", "off"), ("on", "on"), ("0", "on"), ("false", "on")])
def test_the_worker_environment_is_read_by_the_served_cli_rule(host, value, expected):
    """Round 2: the served worker takes the CLI's `_env_choice` (on / off, else the default on), not generate/common.py's."""
    host["procs"][21] = _P(21, WORKER, {"MLX_VLM_SESSION_RETAIN_PROMPT_END": value})
    assert _retention()["session_retain_prompt_end"] == expected
