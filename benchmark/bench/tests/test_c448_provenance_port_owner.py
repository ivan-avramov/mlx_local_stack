"""C448 (3): the manifest's APC state and session-retention flag come from the processes that OWN the stack's ports (the router
on :8000, the worker on the registry's `mlx_port`), never from the first process whose argv merely mentions `mlx-serve` /
`mlx_vlm.server`. Unresolved -> "unknown", never a guess."""

from __future__ import annotations

import sys
import types

import pytest

from bench import provenance as P

ROUTER = ["/stack/.venv/bin/python", "/stack/.venv/bin/mlx-serve", "start"]
WORKER = ["/stack/.venv/bin/python", "-m", "mlx_vlm.server", "--model", "org/m", "--port", "8091"]
DECOY = ["git", "-C", "/stack", "update-index", "--cacheinfo", "160000,abc,src/mlx-serve"]
DECOY_W = ["grep", "-rn", "mlx_vlm.server", "--cache-session-retain-prompt-end", "off"]


class _P:
    def __init__(self, pid, argv, env):
        self.pid, self.info, self._env = pid, {"pid": pid, "cmdline": argv}, env

    def environ(self):
        return dict(self._env)


@pytest.fixture
def host(monkeypatch):
    """A host where decoys come FIRST in any all-process walk."""
    procs = {10: _P(10, DECOY, {"APC_ENABLED": "1"}), 11: _P(11, DECOY_W, {}),
             20: _P(20, ROUTER, {}), 21: _P(21, WORKER + ["--cache-session-retain-prompt-end", "on"], {})}
    fake = types.ModuleType("psutil")
    fake.process_iter = lambda attrs=None: iter(procs.values())
    monkeypatch.setitem(sys.modules, "psutil", fake)
    state = {"listeners": {8000: [20], 8091: [21]}}

    def facts(pid):
        p = procs[pid]
        return {"pid": pid, "argv": list(p.info["cmdline"]), "cmdline": " ".join(p.info["cmdline"]), "cwd": "/stack",
                "env": dict(p._env), "env_error": None}

    monkeypatch.setattr(P, "_process_facts", facts)
    monkeypatch.setattr(P, "router_owner", P._real_router_owner)    # conftest fakes the M50 owner; this tests the real lookup
    monkeypatch.setattr(P, "_psutil_listeners", lambda port: [(pid, "127.0.0.1") for pid in state["listeners"].get(port, [])])
    monkeypatch.setattr(P, "_lsof_listeners", lambda port: [])
    monkeypatch.setattr(P, "_port_listener_pids", lambda port: list(state["listeners"].get(port, [])))
    monkeypatch.setattr(P, "_ppid", lambda pid: {21: 20}.get(pid))
    monkeypatch.delenv("MLX_BENCH_APC", raising=False)
    return state


def test_apc_comes_from_the_router_port_owner_not_a_decoy(host):
    assert P.apc_state() == {"apc_enabled": "0", "source": "process"}


def test_apc_is_unknown_when_no_router_owns_the_port(host):
    host["listeners"].pop(8000)
    assert P.apc_state()["apc_enabled"] == "unknown"


def test_apc_is_unknown_when_the_port_owner_is_not_a_router(host):
    host["listeners"][8000] = [10]                      # the decoy owns :8000
    assert P.apc_state()["apc_enabled"] == "unknown"


def test_retention_comes_from_the_worker_port_owner_not_a_decoy(host):
    doc = {"mlx_port": 8091, "manager_port": 8000}
    st = P.session_retention_state(worker_lookup=lambda: P._worker_cmdline(doc=doc))
    assert st == {"session_retain_prompt_end": "on", "session_retain_source": "worker"}


def test_retention_is_unknown_when_no_worker_owns_the_port(host):
    host["listeners"].pop(8091)
    doc = {"mlx_port": 8091, "manager_port": 8000}
    st = P.session_retention_state(worker_lookup=lambda: P._worker_cmdline(doc=doc))
    assert st["session_retain_prompt_end"] == "unknown"


def test_the_runtime_block_reads_retention_through_the_served_registry_worker_port(host, tmp_path, monkeypatch):
    """The default lookup reads the served registry (`paths.registry_path()`, which M50 binds to the router's config)."""
    from bench import paths
    reg = tmp_path / "main_models.yaml"
    reg.write_text("mlx_port: 8091\nmanager_port: 8000\nmodels: []\n")
    monkeypatch.setattr(paths, "registry_path", lambda: reg)
    block = P._runtime_block(model=None)
    assert block["session_retain_prompt_end"] == "on" and block["session_retain_source"] == "worker"
    assert block["apc_enabled"] == "0" and block["apc_source"] == "process"


def test_an_orphan_worker_without_a_router_is_not_read(host):
    """Cold read R1: no router owns :8000, a stray `mlx_vlm.server` listens on mlx_port -> not the stack's worker."""
    host["listeners"].pop(8000)
    assert P._worker_cmdline(doc={"mlx_port": 8091, "manager_port": 8000}) is None


def test_a_worker_that_does_not_descend_from_the_router_is_not_read(host, monkeypatch):
    monkeypatch.setattr(P, "_ppid", lambda pid: None)
    assert P._worker_cmdline(doc={"mlx_port": 8091, "manager_port": 8000}) is None


def test_a_flagless_worker_reports_its_own_environment_not_the_drivers_default(host, monkeypatch):
    """Cold read R3: the retention default is read in the WORKER's process; its environment decides, not the driver's."""
    doc = {"mlx_port": 8091, "manager_port": 8000}
    flagless = {"pid": 21, "argv": list(WORKER), "cmdline": " ".join(WORKER), "cwd": "/stack",
                "env": {"MLX_VLM_SESSION_RETAIN_PROMPT_END": "off"}, "env_error": None}
    real = P._process_facts
    monkeypatch.setattr(P, "_process_facts", lambda pid: flagless if pid == 21 else real(pid))
    st = P.session_retention_state(worker_lookup=lambda: P._worker_cmdline(doc=doc),
                                   worker_env_lookup=lambda: P._worker_env(doc=doc))
    assert st == {"session_retain_prompt_end": "off", "session_retain_source": "worker-env"}
