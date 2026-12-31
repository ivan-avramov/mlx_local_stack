"""S35-P20 review items (Sol P1/P2/P4, GLM P1) on the reconciler and the probe, OWUI 0.14."""

import importlib.util
import urllib.error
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
WRITE = "/api/v1/system_model/config/update"

# ---------------------------------------------------------------- probe (Sol P1 / GLM P1)

BG_ROUTES = {
    "title": "/api/v1/system_model/title/completions",
    "tags": "/api/v1/system_model/tags/completions",
    "follow_up": "/api/v1/system_model/follow_up/completions",
    "queries": "/api/v1/system_model/queries/completions",
    "auto": "/api/v1/system_model/auto/completions",
}


def load_probe():
    path = ROOT / "benchmark/owui_task_route_probe.py"
    spec = importlib.util.spec_from_file_location("owui_task_route_probe", path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe


def run_probe(monkeypatch, where):
    """Run probe.main() against a fake OWUI. `where[kind]` is 'task' | 'main' | 'none':
    which server log grows when that background task is fired on its 0.14 route.
    Returns (exit_code, [(route, body)]). Routes other than the five 0.14 ones are 404."""
    probe = load_probe()
    counts = {probe.TASK_LOG: 0, probe.MAIN_LOG: 0}
    posts = []
    by_route = {v: k for k, v in BG_ROUTES.items()}

    def req(method, route, token=None, body=None, timeout=600):
        if method == "POST" and route != "/api/v1/auths/signin":
            posts.append((route, body))
            kind = by_route.get(route)
            if kind is None:
                raise urllib.error.HTTPError(route, 404, "Not Found", {}, None)
            target = where[kind]
            if target == "task":
                counts[probe.TASK_LOG] += 1
            elif target == "main":
                counts[probe.MAIN_LOG] += 1
            return 200, {}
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
    monkeypatch.setattr(probe, "count_completions", lambda p: counts[p])
    monkeypatch.setattr(probe.time, "sleep", lambda s: None)
    try:
        result = probe.main()
        code = result or 0
    except SystemExit as e:
        code = e.code
    return code, posts


def test_probe_fires_each_background_task_on_its_014_route(monkeypatch):
    code, posts = run_probe(monkeypatch, {k: "task" for k in BG_ROUTES})
    routes = [r for r, _ in posts]
    assert set(routes) == set(BG_ROUTES.values())
    assert not code  # every call reached the task server: verification passes
    bodies = dict(posts)  # last body per route; queries bodies are all checked below
    for route, body in posts:
        if route == BG_ROUTES["queries"]:
            assert body["type"] in ("web_search", "retrieval")
    for route, body in posts:
        assert body["model"] == "Main-A"
    auto = bodies[BG_ROUTES["auto"]]
    assert isinstance(auto["prompt"], str) and 0 < len(auto["prompt"]) <= 1000
    for kind in ("title", "tags", "follow_up", "queries"):
        assert bodies[BG_ROUTES[kind]]["messages"]


@pytest.mark.parametrize("kind", list(BG_ROUTES))
def test_probe_fails_when_a_call_reaches_the_main_server(monkeypatch, kind):
    where = {k: "task" for k in BG_ROUTES}
    where[kind] = "main"
    code, posts = run_probe(monkeypatch, where)
    assert BG_ROUTES[kind] in [r for r, _ in posts]
    assert code, f"misrouted {kind} call must make the probe exit nonzero"


@pytest.mark.parametrize("kind", list(BG_ROUTES))
def test_probe_fails_when_a_call_produces_no_task_server_completion(monkeypatch, kind):
    where = {k: "task" for k in BG_ROUTES}
    where[kind] = "none"
    code, posts = run_probe(monkeypatch, where)
    assert BG_ROUTES[kind] in [r for r, _ in posts]
    assert code, f"a {kind} call with no task-server completion must make the probe exit nonzero"


# ---------------------------------------------------------------- Sol P2: null per-task models


@pytest.mark.parametrize("field", PER_TASK)
def test_reconciler_normalizes_a_null_per_task_model_in_the_write(field):
    m = module()
    api = API()
    api.tasks[field] = None
    models, settings = desired()
    m.reconcile(api, models, settings, *ARGS, apply=True)
    sent = [p for r, p in api.writes if r == WRITE]
    assert sent, "SYSTEM_MODEL was 'Old', so a write must happen"
    assert all(p[field] == "" for p in sent), "a null must not be written back"


def test_reconciler_keeps_a_per_task_model_that_is_the_task_model_and_normalizes_null_beside_it():
    m = module()
    api = API()
    api.tasks["TAGS_GENERATION_MODEL"] = "Task-A"
    api.tasks["TITLE_GENERATION_MODEL"] = None
    models, settings = desired()
    m.reconcile(api, models, settings, *ARGS, apply=True)
    sent = [p for r, p in api.writes if r == WRITE][-1]
    assert sent["TAGS_GENERATION_MODEL"] == "Task-A"
    assert sent["TITLE_GENERATION_MODEL"] == ""


def test_reconciler_a_missing_per_task_key_stays_distinct_from_null():
    m = module()
    api = API()
    del api.tasks["TITLE_GENERATION_MODEL"]
    models, settings = desired()
    with pytest.raises(Exception, match="TITLE_GENERATION_MODEL"):
        m.reconcile(api, models, settings, *ARGS, apply=True)
    assert not [w for w in api.writes if w[0] == WRITE]


# ---------------------------------------------------------------- Sol P4: 4xx names the fields


class Resp:
    def __init__(self, code, payload):
        self.status_code = code
        self.ok = 200 <= code < 300
        self._p = payload
        self.text = str(payload)

    def json(self):
        return self._p


@pytest.mark.parametrize("code", [400, 422])
def test_reconciler_a_rejected_system_model_write_names_the_form_fields(monkeypatch, code):
    m = module()
    fake = API()
    body = {
        "detail": [
            {"loc": ["body", "ENABLE_TITLE_GENERATION"], "msg": "Field required", "type": "missing"},
            {"loc": ["body", "TAGS_GENERATION_PROMPT_TEMPLATE"], "msg": "Field required", "type": "missing"},
        ]
    }

    def request(method, url, headers=None, json=None, timeout=None):
        route = url[len("http://owui"):]
        if method == "GET":
            return Resp(200, fake.get(route))
        if route == WRITE:
            return Resp(code, body)
        return Resp(200, fake.post(route, json))

    monkeypatch.setattr(m.requests, "request", request)
    models, settings = desired()
    with pytest.raises(Exception) as e:
        m.reconcile(m.API("http://owui", {}), models, settings, *ARGS, apply=True)
    msg = str(e.value)
    assert "ENABLE_TITLE_GENERATION" in msg and "TAGS_GENERATION_PROMPT_TEMPLATE" in msg
    assert "system_model/config" in msg
