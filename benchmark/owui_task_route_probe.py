#!/usr/bin/env python3
"""Prove which model server OpenWebUI's post-response task calls actually hit.

Question under test: OWUI (>= 0.14) resolves the model for title / tags /
follow-up generation through ``utils/task.py:get_system_model_id``, read from
``/api/v1/system_model/config``, which gates on the CHAT model's
``connection_type``:

    per-task <TASK>_GENERATION_MODEL non-empty:          that model
    if models[chat_model]['connection_type'] == 'local': use SYSTEM_MODEL
    else:                                                use SYSTEM_MODEL_EXTERNAL
    fallback:                                            the CHAT model itself

``routers/openai.py`` defaults ``connection_type`` to ``'external'`` for a
connection with no explicit api_config entry, so a config that sets only
SYSTEM_MODEL (or a stray per-task override) can silently send every task call
to the main chat model with thinking enabled instead of the task model Qwen2.5-1.5B-Instruct-4bit on the task
port. (Before 0.14 the same gate read TASK_MODEL / TASK_MODEL_EXTERNAL from
``/api/v1/tasks/config``; that route is now an unrelated to-do feature.)

This probe answers it by observation, not by reading source: it counts
``Request completed`` lines in BOTH server logs, fires one task call per task
route through OWUI's own endpoints (/api/v1/system_model/{title,tags,follow_up,
queries,auto}/completions), and reports which log grew. It exits 1 when any call
reaches the main server or produces no task-server completion.

Usage (stack must be up):
    uv run python benchmark/owui_task_route_probe.py
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

OWUI = os.environ.get("OWUI_URL", "http://localhost:3000")
EMAIL = os.environ.get("OWUI_ADMIN_EMAIL", "admin@a.a")
PASSWORD = os.environ.get("OWUI_ADMIN_PASSWORD", "admin")
TASK_LOG = os.environ.get("TASK_MODEL_LOG_FILE", "logs/task_model.log")
MAIN_LOG = "logs/main_model.log"

# OWUI >= 0.14 serves every background-task completion on the system-model
# router (routers/system_model.py): /api/v1/system_model/<route>/completions.
# (/api/v1/tasks is now an unrelated to-do feature; pre-0.14 is a non-goal.)
TASK_ROUTE_PREFIX = "/api/v1/system_model"
# (label, route, per-task override field, route-specific payload extras).
# queries reads `type` (web_search / retrieval, each with its own enable flag);
# auto reads `prompt` (length-checked against the input max) and `type`.
TASK_CALLS = (
    ("title", "title", "TITLE_GENERATION_MODEL", {}),
    ("tags", "tags", "TAGS_GENERATION_MODEL", {}),
    ("follow_up", "follow_up", "FOLLOW_UP_GENERATION_MODEL", {}),
    ("q:search", "queries", "QUERY_GENERATION_MODEL", {"type": "web_search"}),
    ("q:retrieve", "queries", "QUERY_GENERATION_MODEL", {"type": "retrieval"}),
    ("auto", "auto", "AUTOCOMPLETE_GENERATION_MODEL",
     {"type": "general", "prompt": "To limit asyncio concurrency to N, use"}),
)

# OWUI >= 0.14 system-model config (routers/system_model.py); kept in step with
# openwebui-init/reconcile_models.py (not imported: that lives in the init container).
SYSTEM_MODEL_ROUTE = "/api/v1/system_model/config"
PER_TASK_MODEL_FIELDS = (
    "TITLE_GENERATION_MODEL",
    "FOLLOW_UP_GENERATION_MODEL",
    "TAGS_GENERATION_MODEL",
    "QUERY_GENERATION_MODEL",
    "AUTOCOMPLETE_GENERATION_MODEL",
)


def _req(method, path, token=None, body=None, timeout=600):
    url = path if path.startswith("http") else f"{OWUI}{path}"
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        raw = resp.read()
    return resp.status, (json.loads(raw) if raw else None)


def signin():
    try:
        _, d = _req("POST", "/api/v1/auths/signin", body={"email": EMAIL, "password": PASSWORD})
        return d["token"]
    except urllib.error.HTTPError as e:
        sys.exit(f"signin failed: HTTP {e.code} {e.read()[:200]!r}")


def count_completions(path):
    """Count served requests in an mlx-vlm / mlx-serve log."""
    if not os.path.exists(path):
        return 0
    with open(path, "r", errors="replace") as f:
        return sum(1 for line in f if "Request completed" in line)


def main():
    token = signin()
    print(f"authenticated to {OWUI}\n")

    # --- 1. What does OWUI think the task model is? ---
    try:
        _, cfg = _req("GET", SYSTEM_MODEL_ROUTE, token)
    except urllib.error.HTTPError as e:
        sys.exit(f"GET {SYSTEM_MODEL_ROUTE} failed: HTTP {e.code}; OWUI's system-model API may have changed")
    except json.JSONDecodeError:
        sys.exit(f"GET {SYSTEM_MODEL_ROUTE}: expected JSON; OWUI's system-model API may have changed")
    if not isinstance(cfg, dict):
        sys.exit(f"GET {SYSTEM_MODEL_ROUTE}: expected a JSON object")
    missing = [k for k in ("SYSTEM_MODEL", "SYSTEM_MODEL_EXTERNAL") + PER_TASK_MODEL_FIELDS if k not in cfg]
    if missing:
        sys.exit(f"GET {SYSTEM_MODEL_ROUTE}: missing field(s) {', '.join(missing)}")
    tm = cfg.get("SYSTEM_MODEL")
    tme = cfg.get("SYSTEM_MODEL_EXTERNAL")
    task_fields = PER_TASK_MODEL_FIELDS + tuple(
        sorted(k for k in cfg if k.endswith("_GENERATION_MODEL") and k not in PER_TASK_MODEL_FIELDS)
    )
    print(f"=== system-model config ({SYSTEM_MODEL_ROUTE}) ===")
    print(f"  {'SYSTEM_MODEL':30s} = {tm!r}")
    print(f"  {'SYSTEM_MODEL_EXTERNAL':30s} = {tme!r}")
    for k in task_fields:
        print(f"  {k:30s} = {cfg.get(k)!r}")
    for k in ("ENABLE_TITLE_GENERATION", "ENABLE_TAGS_GENERATION", "ENABLE_FOLLOW_UP_GENERATION",
              "ENABLE_AUTOCOMPLETE_GENERATION", "AUTOCOMPLETE_GENERATION_INPUT_MAX_LENGTH"):
        if k in cfg:
            print(f"  {k} = {cfg[k]}")

    # --- 2. The gate: connection_type per model ---
    _, models = _req("GET", "/api/models", token)
    entries = models.get("data", models) if isinstance(models, dict) else models
    print("\n=== models / connection_type (the gate) ===")
    chat_model = None
    for m in entries:
        mid = m.get("id")
        ct = m.get("connection_type")
        owned = m.get("owned_by")
        print(f"  {mid!r:60s} connection_type={ct!r} owned_by={owned!r}")
        if mid and mid != tm and owned != "arena" and chat_model is None:
            chat_model = mid
    if chat_model is None:
        sys.exit("no non-task chat model found in /api/models")

    ids = {m.get("id") for m in entries}
    ct = next((m.get("connection_type") for m in entries if m.get("id") == chat_model), None)
    base = tm if ct == "local" else tme
    base = base if base and base in ids else chat_model
    print(f"\n  chat model under test : {chat_model}")
    print(f"  its connection_type   : {ct!r}")
    for label, _route, field, _extra in TASK_CALLS:
        override = cfg.get(field) or ""
        predicted = override if override and override in ids else base
        print(f"  => get_system_model_id predicts for {label:10s}: {predicted}"
              f"  ({'TASK MODEL' if predicted == tm else 'MISROUTED'})")

    # --- 3. Observe it: fire one task call per route, count both logs ---
    messages = [
        {"role": "user", "content": "How do I limit asyncio concurrency to N?"},
        {"role": "assistant", "content": "Use an asyncio.Semaphore bounded to N."},
    ]
    print("\n=== observed routing ===")
    print(f"{'kind':10s} {'http':>6s} {'task:8092':>10s} {'main:8000':>10s} {'elapsed':>9s}  verdict")
    failures = []
    for label, route, _field, extra in TASK_CALLS:
        path = f"{TASK_ROUTE_PREFIX}/{route}/completions"
        before_task, before_main = count_completions(TASK_LOG), count_completions(MAIN_LOG)
        status, err = None, None
        t0 = time.time()
        try:
            status, _ = _req(
                "POST",
                path,
                token,
                body={"model": chat_model, "messages": messages, "chat_id": f"probe-{label}", **extra},
            )
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}"
        elapsed = time.time() - t0
        # mlx-vlm flushes its log after the response; give it a moment.
        time.sleep(1.0)
        d_task = count_completions(TASK_LOG) - before_task
        d_main = count_completions(MAIN_LOG) - before_main
        if d_main:
            verdict = "*** MISROUTED to main (:8000) ***" if not d_task else "*** both grew: main reached ***"
        elif d_task:
            verdict = "TASK MODEL (:8092)"
        else:
            # A 200 with {'detail': '... disabled'} lands here too: nothing ran.
            verdict = f"*** no task-server completion ({err or 'no request served'}) ***"
        if verdict != "TASK MODEL (:8092)":
            failures.append(f"POST {path} [{label}]: {verdict.strip('* ')}")
        print(f"{label:10s} {str(status or err):>6s} {d_task:>10d} {d_main:>10d} {elapsed:>8.2f}s  {verdict}")

    print(
        "\nNote: mlx-serve routes :8000 to a worker, so a misrouted call also shows up in\n"
        "~/.mlx-serve/logs and loads/holds the big model. Cross-check elapsed time: the\n"
        "1.5B answers these in ~0.6-1.3s, a thinking 27B/35B in tens of seconds."
    )
    if failures:
        print("\nTASK ROUTE PROBE FAILED:")
        for f in failures:
            print(f"  {f}")
        sys.exit(1)
    print(f"\nTask route probe passed: all {len(TASK_CALLS)} task calls completed on the task server only.")


if __name__ == "__main__":
    main()
