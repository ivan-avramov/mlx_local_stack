# S35-P20 — port the OWUI bring-up to OpenWebUI 0.14 (official releases, `:latest`)

Version 1.0 (2026-12-10, designer; four-eyes light). Rulings: operator 2026-12-10 — upgrade to the latest OWUI, unpinned with
automatic updates, official releases only (`ghcr.io/open-webui/open-webui:latest`, not the dev `:main`).

## Goal

The daily driver's `runserver.sh` brings up OpenWebUI and `openwebui-init` reconciles it over HTTP (models, defaults, the task
model, retrieval, functions). OpenWebUI 0.14.0 (both `:main` and `:latest` today) moved the task-model configuration from
`/api/v1/tasks/config` (+ `/update`) to `/api/v1/system_model/config` (+ `/update`) and renamed its fields (`TASK_MODEL` →
`SYSTEM_MODEL`, `TASK_MODEL_EXTERNAL` → `SYSTEM_MODEL_EXTERNAL`, plus per-task `*_GENERATION_MODEL` fields); `/api/v1/tasks` is
now an unrelated to-do feature. Init therefore dies (`GET /api/v1/tasks/config: expected JSON`) and the daily driver does not come
up. Solving it means the bring-up runs against OWUI 0.14 releases: every task-model read / write / assertion uses the new route and
fields, background tasks (title, follow-up, tags, queries, autocomplete) route to the registry's task model, and a future API change
still fails loudly at bring-up instead of silently misrouting.

## Facts (designer, read from the 0.14.0 image)

- `routers/system_model.py`: `GET /config` returns the keys of `SYSTEM_MODEL_CONFIG_KEYS` (`SYSTEM_MODEL`, `SYSTEM_MODEL_EXTERNAL`,
  `SYSTEM_MODEL_PARAMS`, `TITLE_GENERATION_MODEL`, `FOLLOW_UP_GENERATION_MODEL`, `TAGS_GENERATION_MODEL`, `QUERY_GENERATION_MODEL`,
  `AUTOCOMPLETE_GENERATION_MODEL`, the enable flags and prompt templates incl. `ENABLE_AUTOCOMPLETE_GENERATION`,
  `AUTOCOMPLETE_GENERATION_INPUT_MAX_LENGTH`); `POST /config/update` takes `SystemModelConfigForm` (the same fields; the enable
  flags and templates are required, the per-task models default to `''`) and returns the stored config.
- `utils/task.get_system_model_id`: a local-connection model uses `SYSTEM_MODEL`, any other uses `SYSTEM_MODEL_EXTERNAL`, each only
  when present in the model list; a per-task `*_GENERATION_MODEL` that is non-empty overrides for that task.
- Every other route init uses is unchanged in 0.14 (`auths/signin`, `models/base|export|create|model/update|model/delete`,
  `configs/models`, `retrieval/config|embedding (+update)`, `functions/...`).

## Scope

1. `openwebui-init/init.py`: `apply_task_model_config` and the task-routing assertion use `/api/v1/system_model/config` (+ `/update`);
   desired `SYSTEM_MODEL` = `SYSTEM_MODEL_EXTERNAL` = the registry's task model; every per-task `*_GENERATION_MODEL` is `''` or the
   task model (an override to any other model is reconciled to `''`); the existing autocomplete settings carried over under their
   0.14 names; the assertion refuses (exit 1, as today) unless both system-model fields equal the task model, the task model is in
   `/api/models`, and no per-task override points elsewhere.
2. `openwebui-init/reconcile_models.py`: the state read, the diff and the update use the new route and fields; the after-check
   verifies `SYSTEM_MODEL` / `SYSTEM_MODEL_EXTERNAL` (and the per-task overrides) equal the task model.
3. `benchmark/owui_task_route_probe.py`: reads the new route and reports the new fields.
4. `docker-compose.yml`: `ghcr.io/open-webui/open-webui:latest` (official releases, still unpinned); the comments that say `:main`
   are updated; `openwebui-init`'s docstrings that describe the old API are updated.
5. A route or field the code relies on that a future release drops refuses loudly (exit 1 with the route / field named), never a
   silent skip.

## Settled constraints

Unpinned official releases (operator); no seed file (AGENTS: settings by `init.py` HTTP reconciliation); `configgen` outputs and
`models_config.json` / `model_settings.json` unchanged unless a field name in them must follow (state why).

## Acceptance

Unit tests (the existing `configgen/tests/test_owui_reconcile.py` fake API moved to the 0.14 routes / fields by the test-writer,
plus failing-case tests for scope 1–5); then live, by the designer: `runserver.sh` brings OWUI 0.14 up and init passes; the OWUI
e2e gate (`scripts/websearch/owui_e2e_gate.py`) passes; `benchmark/owui_task_route_probe.py` shows the task model on every route;
the S35-P2 smoke re-run passes.

## Non-goals

Pinning a version; supporting pre-0.14 OWUI; OWUI features beyond what init already configures.
