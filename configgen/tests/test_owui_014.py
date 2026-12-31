"""S35-P20: reconciler, probe and compose against the OpenWebUI 0.14 system-model API."""

import importlib.util
from pathlib import Path

import pytest

from configgen.tests.test_owui_reconcile import API, desired, module

ROOT = Path(__file__).resolve().parents[2]
ARGS = ("http://main/v1", "http://task/v1")
PER_TASK = (
    "TITLE_GENERATION_MODEL",
    "FOLLOW_UP_GENERATION_MODEL",
    "TAGS_GENERATION_MODEL",
    "QUERY_GENERATION_MODEL",
    "AUTOCOMPLETE_GENERATION_MODEL",
)


class Recorder(API):
    """Fake API that remembers every route touched."""

    def __init__(self):
        super().__init__()
        self.routes = []

    def get(self, route):
        self.routes.append(route)
        return super().get(route)

    def post(self, route, payload):
        self.routes.append(route)
        return super().post(route, payload)


def test_reconciler_reads_and_writes_the_system_model_route_only():
    m = module()
    api = Recorder()
    models, settings = desired()
    m.reconcile(api, models, settings, *ARGS, apply=True)
    assert "/api/v1/system_model/config" in api.routes
    assert "/api/v1/system_model/config/update" in api.routes
    assert not [r for r in api.routes if r.startswith("/api/v1/tasks")]
    assert api.tasks["SYSTEM_MODEL"] == "Task-A"
    assert api.tasks["SYSTEM_MODEL_EXTERNAL"] == "Task-A"
    assert "TASK_MODEL" not in api.tasks and "TASK_MODEL_EXTERNAL" not in api.tasks


@pytest.mark.parametrize("field", PER_TASK)
def test_per_task_override_elsewhere_is_reconciled_to_empty(field):
    m = module()
    api = API()
    api.tasks[field] = "Main-A"
    models, settings = desired()
    m.reconcile(api, models, settings, *ARGS, apply=True)
    assert api.tasks[field] == ""
    assert api.tasks["OTHER"] == "keep"


def test_per_task_override_to_the_task_model_is_accepted_and_second_run_is_noop():
    m = module()
    api = API()
    api.tasks["TITLE_GENERATION_MODEL"] = "Task-A"
    models, settings = desired()
    m.reconcile(api, models, settings, *ARGS, apply=True)
    assert api.tasks["TITLE_GENERATION_MODEL"] in ("", "Task-A")
    api.writes.clear()
    m.reconcile(api, models, settings, *ARGS, apply=True)
    assert api.writes == []


def test_dry_run_reports_task_change_without_writing():
    m = module()
    api = API()
    models, settings = desired()
    changed = m.reconcile(api, models, settings, *ARGS, apply=False)
    assert changed["system_model"] is True
    assert not api.writes


def test_ignored_system_model_write_fails_readback():
    m = module()
    api = API()
    api.ignore_updates = True
    models, settings = desired()
    with pytest.raises(RuntimeError, match="verification"):
        m.reconcile(api, models, settings, *ARGS, apply=True)


def test_aftercheck_rejects_a_surviving_per_task_override():
    m = module()
    api = API()
    original = api.post

    def post(route, payload):
        if route == "/api/v1/system_model/config/update":
            payload = {**payload, "TAGS_GENERATION_MODEL": "Main-A"}
        return original(route, payload)

    api.post = post
    models, settings = desired()
    with pytest.raises(RuntimeError, match="verification"):
        m.reconcile(api, models, settings, *ARGS, apply=True)


def test_reconciler_route_missing_fails_loudly_naming_the_route():
    m = module()
    api = API()
    original = api.get

    def get(route):
        if route == "/api/v1/system_model/config":
            raise RuntimeError("GET /api/v1/system_model/config: expected JSON")
        return original(route)

    api.get = get
    models, settings = desired()
    with pytest.raises(Exception, match="system_model/config"):
        m.reconcile(api, models, settings, *ARGS, apply=True)
    assert not api.writes


def test_reconciler_missing_system_field_refuses_not_silently_skips():
    m = module()
    api = API()
    del api.tasks["SYSTEM_MODEL_EXTERNAL"]
    api.ignore_updates = True
    models, settings = desired()
    with pytest.raises(Exception, match="SYSTEM_MODEL|verification"):
        m.reconcile(api, models, settings, *ARGS, apply=True)


def test_probe_reads_the_system_model_route(monkeypatch, capsys):
    path = ROOT / "benchmark/owui_task_route_probe.py"
    spec = importlib.util.spec_from_file_location("owui_task_route_probe", path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    seen = []

    def req(method, route, token=None, body=None, timeout=600):
        seen.append((method, route))
        if route == "/api/v1/auths/signin":
            return 200, {"token": "t"}
        if route == "/api/v1/system_model/config":
            return 200, {
                "SYSTEM_MODEL": "Task-A",
                "SYSTEM_MODEL_EXTERNAL": "Task-A",
                **{k: "" for k in PER_TASK},
                "ENABLE_TITLE_GENERATION": True,
            }
        if route == "/api/models":
            return 200, {
                "data": [
                    {"id": "Task-A", "connection_type": "local"},
                    {"id": "Main-A", "connection_type": "local"},
                ]
            }
        raise AssertionError(route)

    monkeypatch.setattr(probe, "_req", req)
    monkeypatch.setattr(probe, "count_completions", lambda p: 0)
    try:
        probe.main()
    except (SystemExit, Exception):
        pass  # later steps fire task calls; only the config read is under test
    assert ("GET", "/api/v1/system_model/config") in seen
    assert ("GET", "/api/v1/tasks/config") not in seen
    out = capsys.readouterr().out
    assert "SYSTEM_MODEL" in out
    assert "TASK_MODEL" not in out


def test_compose_uses_the_official_latest_image():
    text = (ROOT / "docker-compose.yml").read_text()
    assert "ghcr.io/open-webui/open-webui:latest" in text
    assert "ghcr.io/open-webui/open-webui:main" not in text
