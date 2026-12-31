"""S35-P20 review items on init.py (Sol P2/P4/P5, GLM P2), OWUI 0.14."""

import re
from pathlib import Path

import pytest

from test_system_model import MODELS, PER_TASK, TASK, Env, R, good_cfg

import init

INIT_SRC = (Path(__file__).resolve().parents[1] / "init.py").read_text()


# ---------------------------------------------------------------- Sol P2: null per-task models


@pytest.mark.parametrize("field", PER_TASK)
def test_apply_normalizes_a_null_per_task_model_in_the_write(monkeypatch, field):
    env = Env(monkeypatch, good_cfg(SYSTEM_MODEL="Old", **{field: None}))
    init.apply_task_model_config({})
    assert env.sent is not None
    assert env.sent[field] == ""


def test_apply_keeps_a_per_task_model_equal_to_the_task_model_and_normalizes_null_beside_it(monkeypatch):
    env = Env(monkeypatch, good_cfg(SYSTEM_MODEL="Old", TAGS_GENERATION_MODEL=TASK,
                                    TITLE_GENERATION_MODEL=None))
    init.apply_task_model_config({})
    assert env.sent["TAGS_GENERATION_MODEL"] == TASK
    assert env.sent["TITLE_GENERATION_MODEL"] == ""


def test_apply_a_missing_per_task_key_stays_distinct_from_null(monkeypatch):
    cfg = good_cfg(SYSTEM_MODEL="Old")
    del cfg["TITLE_GENERATION_MODEL"]
    env = Env(monkeypatch, cfg)
    with pytest.raises(Exception, match="TITLE_GENERATION_MODEL"):
        init.apply_task_model_config({})
    assert env.sent is None


# ---------------------------------------------------------------- Sol P4: 4xx names the fields


@pytest.mark.parametrize("code", [400, 422])
def test_apply_a_rejected_write_names_the_rejected_form_fields(monkeypatch, code):
    env = Env(monkeypatch, good_cfg(SYSTEM_MODEL="Old"))
    env.post_response = lambda j: R(code, {"detail": [
        {"loc": ["body", "ENABLE_TITLE_GENERATION"], "msg": "Field required", "type": "missing"},
        {"loc": ["body", "TAGS_GENERATION_PROMPT_TEMPLATE"], "msg": "Field required", "type": "missing"},
    ]})
    with pytest.raises(Exception) as e:
        init.apply_task_model_config({})
    msg = str(e.value)
    assert "ENABLE_TITLE_GENERATION" in msg and "TAGS_GENERATION_PROMPT_TEMPLATE" in msg
    assert "system_model/config" in msg


# ---------------------------------------------------------------- Sol P5: the autocomplete comment


def _comments():
    return "\n".join(
        line.strip() for line in INIT_SRC.splitlines() if line.strip().startswith("#")
    )


def test_autocomplete_comment_states_the_server_side_character_check():
    text = _comments()
    assert "generate_autocompletion" in text
    assert "400" in text
    assert re.search(r"character", text, re.I)
    # the 0.11-era claim is false in 0.14 and must be gone
    assert "never reads it" not in text
    assert "enforced client-side" not in text


# ---------------------------------------------------------------- GLM P2: mirror agent: handling


def test_assert_does_not_report_a_chat_model_for_an_ignored_agent_override(monkeypatch, capsys):
    # OWUI ignores a per-task override that starts with "agent:" (falls through to the system
    # model), so no chat model resolves anywhere but the task model: the refusal is about the
    # override field only, and must not list the chat model as misrouted.
    models = MODELS + [{"id": "agent:bar", "connection_type": "external"}]
    models = [{"id": "Chat-Z", "connection_type": "local"}] + models
    Env(monkeypatch, good_cfg(TITLE_GENERATION_MODEL="agent:bar"), models=models)
    with pytest.raises(SystemExit) as e:
        init.assert_task_model_routing({})
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "TITLE_GENERATION_MODEL" in out
    assert "Chat-Z" not in out


def test_assert_accepts_an_agent_chat_model_when_the_system_model_fields_are_right(monkeypatch):
    models = MODELS + [{"id": "agent:foo"}]
    Env(monkeypatch, good_cfg(), models=models)
    init.assert_task_model_routing({})
