"""init.apply_task_model_config / assert_task_model_routing on the OWUI 0.14 system-model API."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

for _k, _v in {
    "OWUI_URL": "http://owui.invalid",
    "OWUI_ADMIN_EMAIL": "x@example.invalid",
    "OWUI_ADMIN_PASSWORD": "x",
}.items():
    os.environ.setdefault(_k, _v)

import init  # noqa: E402

TASK = "Task-A"
READ = "/api/v1/system_model/config"
WRITE = "/api/v1/system_model/config/update"
PER_TASK = (
    "TITLE_GENERATION_MODEL",
    "FOLLOW_UP_GENERATION_MODEL",
    "TAGS_GENERATION_MODEL",
    "QUERY_GENERATION_MODEL",
    "AUTOCOMPLETE_GENERATION_MODEL",
)


class R:
    def __init__(self, code, payload=None, bad_json=False):
        self.status_code = code
        self._p = payload
        self._bad = bad_json
        self.text = "<html>spa</html>" if bad_json else ""

    def json(self):
        if self._bad:
            raise ValueError("not json")
        return self._p


def good_cfg(**over):
    cfg = {
        "SYSTEM_MODEL": TASK,
        "SYSTEM_MODEL_EXTERNAL": TASK,
        **{k: "" for k in PER_TASK},
        "ENABLE_TITLE_GENERATION": True,
        "ENABLE_AUTOCOMPLETE_GENERATION": True,
        "AUTOCOMPLETE_GENERATION_INPUT_MAX_LENGTH": 1000,
    }
    cfg.update(over)
    return cfg


MODELS = [
    {"id": TASK, "connection_type": "local"},
    {"id": "Main-A", "connection_type": "local"},
    {"id": "Ext-A", "connection_type": "external"},
]


class Env:
    def __init__(self, monkeypatch, cfg, models=None, read=None):
        self.cfg = cfg
        self.models = MODELS if models is None else models
        self.read = read  # override response for the read route
        self.urls = []
        self.sent = None
        self.post_response = None  # callable(json) -> R, overrides the write reply
        monkeypatch.setattr(init, "TASK_MODEL", TASK)
        monkeypatch.setattr(init.requests, "get", self.get)
        monkeypatch.setattr(init.requests, "post", self.post)

    def get(self, url, headers=None):
        self.urls.append(url)
        if url.endswith(READ):
            return self.read if self.read is not None else R(200, dict(self.cfg))
        if url.endswith("/api/models"):
            return R(200, {"data": self.models})
        return R(404, {"detail": "Not Found"})

    def post(self, url, headers=None, json=None):
        self.urls.append(url)
        if not url.endswith(WRITE):
            return R(404, {"detail": "Not Found"})
        self.sent = dict(json)
        if self.post_response:
            return self.post_response(json)
        return R(200, dict(json))


def test_apply_reads_and_writes_the_system_model_route(monkeypatch):
    env = Env(monkeypatch, good_cfg(SYSTEM_MODEL="Old", SYSTEM_MODEL_EXTERNAL="Old"))
    init.apply_task_model_config({})
    assert env.sent["SYSTEM_MODEL"] == TASK
    assert env.sent["SYSTEM_MODEL_EXTERNAL"] == TASK
    assert env.sent["ENABLE_AUTOCOMPLETE_GENERATION"] is True
    assert env.sent["AUTOCOMPLETE_GENERATION_INPUT_MAX_LENGTH"] == 1000
    assert "TASK_MODEL" not in env.sent and "TASK_MODEL_EXTERNAL" not in env.sent
    assert not [u for u in env.urls if "/api/v1/tasks" in u]


def test_apply_is_a_noop_when_already_correct(monkeypatch):
    env = Env(monkeypatch, good_cfg())
    init.apply_task_model_config({})
    assert env.sent is None


@pytest.mark.parametrize("field", PER_TASK)
def test_apply_reconciles_a_per_task_override_elsewhere_to_empty(monkeypatch, field):
    env = Env(monkeypatch, good_cfg(**{field: "Main-A"}))
    init.apply_task_model_config({})
    assert env.sent[field] == ""


def test_apply_accepts_a_per_task_override_equal_to_the_task_model(monkeypatch):
    env = Env(monkeypatch, good_cfg(TITLE_GENERATION_MODEL=TASK))
    init.apply_task_model_config({})
    assert env.sent is None or env.sent["TITLE_GENERATION_MODEL"] in ("", TASK)


def test_apply_preserves_unmanaged_fields(monkeypatch):
    env = Env(monkeypatch, good_cfg(SYSTEM_MODEL="Old", TITLE_GENERATION_PROMPT_TEMPLATE="keep"))
    init.apply_task_model_config({})
    assert env.sent["TITLE_GENERATION_PROMPT_TEMPLATE"] == "keep"
    assert env.sent["ENABLE_TITLE_GENERATION"] is True


def test_apply_missing_route_fails_naming_it(monkeypatch):
    Env(monkeypatch, good_cfg(), read=R(404, {"detail": "Not Found"}))
    with pytest.raises(Exception, match="system_model/config"):
        init.apply_task_model_config({})


def test_apply_non_json_fails_naming_the_route(monkeypatch):
    Env(monkeypatch, good_cfg(), read=R(200, bad_json=True))
    with pytest.raises(Exception, match="system_model/config"):
        init.apply_task_model_config({})


def test_apply_refuses_when_the_write_response_drops_a_field(monkeypatch):
    env = Env(monkeypatch, good_cfg(SYSTEM_MODEL="Old"))
    env.post_response = lambda j: R(
        200, {k: v for k, v in j.items() if k != "SYSTEM_MODEL_EXTERNAL"}
    )
    with pytest.raises(Exception, match="SYSTEM_MODEL|verification"):
        init.apply_task_model_config({})


def test_assert_passes_on_a_correct_state_and_never_calls_the_old_route(monkeypatch, capsys):
    env = Env(monkeypatch, good_cfg())
    init.assert_task_model_routing({})
    assert any(u.endswith(READ) for u in env.urls)
    assert not [u for u in env.urls if "/api/v1/tasks" in u]
    assert "verified" in capsys.readouterr().out


@pytest.mark.parametrize(
    "over",
    [
        {"SYSTEM_MODEL": "Main-A"},
        {"SYSTEM_MODEL_EXTERNAL": "Main-A"},
        {"SYSTEM_MODEL": ""},
        {"SYSTEM_MODEL_EXTERNAL": ""},
    ],
)
def test_assert_refuses_a_wrong_system_model(monkeypatch, capsys, over):
    Env(monkeypatch, good_cfg(**over))
    with pytest.raises(SystemExit) as e:
        init.assert_task_model_routing({})
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "could not read" not in out and "SYSTEM_MODEL" in out


def test_assert_refuses_when_the_task_model_is_not_served(monkeypatch, capsys):
    Env(monkeypatch, good_cfg(), models=[m for m in MODELS if m["id"] != TASK])
    with pytest.raises(SystemExit) as e:
        init.assert_task_model_routing({})
    assert e.value.code == 1
    assert "could not read" not in capsys.readouterr().out


@pytest.mark.parametrize("field", PER_TASK)
def test_assert_refuses_a_per_task_override_elsewhere(monkeypatch, capsys, field):
    Env(monkeypatch, good_cfg(**{field: "Main-A"}))
    with pytest.raises(SystemExit) as e:
        init.assert_task_model_routing({})
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "could not read" not in out and field in out


def test_assert_accepts_a_per_task_override_equal_to_the_task_model(monkeypatch):
    Env(monkeypatch, good_cfg(TITLE_GENERATION_MODEL=TASK))
    init.assert_task_model_routing({})


@pytest.mark.parametrize("read", [R(404, {"detail": "Not Found"}), R(200, bad_json=True)])
def test_assert_refuses_a_missing_or_non_json_route_naming_it(monkeypatch, capsys, read):
    Env(monkeypatch, good_cfg(), read=read)
    with pytest.raises(SystemExit) as e:
        init.assert_task_model_routing({})
    assert e.value.code == 1
    assert "system_model/config" in capsys.readouterr().out


def test_assert_refuses_when_the_system_fields_are_absent(monkeypatch, capsys):
    cfg = good_cfg()
    del cfg["SYSTEM_MODEL"], cfg["SYSTEM_MODEL_EXTERNAL"]
    Env(monkeypatch, cfg)
    with pytest.raises(SystemExit) as e:
        init.assert_task_model_routing({})
    assert e.value.code == 1
    assert "could not read" not in capsys.readouterr().out
