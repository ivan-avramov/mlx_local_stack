#!/bin/bash
set -euo pipefail

ENV_FILE="$(dirname "$0")/.env"
TASK_MODEL_HOST="127.0.0.1"
MAIN_MODEL_HOST="127.0.0.1"
export TASK_MODEL_PORT="8092"
# Exported: openwebui-init needs it to mark the main router's OWUI connection
# 'local', without which OWUI routes every task call to the chat model.
export MAIN_MODEL_PORT="8000"
TASK_MODEL_URL="http://${TASK_MODEL_HOST}:${TASK_MODEL_PORT}"
MAIN_MODEL_URL="http://${MAIN_MODEL_HOST}:${MAIN_MODEL_PORT}"

# TASK_MODEL is resolved from checked generated settings after configgen check.

OWUI_URL=http://localhost:3000
export HF_HOME="${HOME}/.cache/huggingface"
export MLX_VLM_LOG_FILE="logs/mlx_vlm.log"
export MLX_VLM_LOG_LEVEL="INFO"
# OpenWebUI's RAG embedding model, CO-HOSTED by the task-model server below.
#
# Hardcoded here, not in main_models.yaml: that file is the mlx-serve registry,
# and this model must never become a router model. Routing embeddings through
# the :8000 router would be actively harmful anyway -- mlx-serve's
# /v1/embeddings calls process_manager.unload() first, so every chunk and every
# query would evict the resident chat model.
#
# It shares the task model's process rather than taking a third one because
# mlx_vlm puts embedding models in their own cache group
# (server/app.py::_cache_group_for_cache), so the two live side by side.
# Verified 2026-09-16: after serving embeddings, :8092/v1/models lists both and
# no `Loading model:` line appears -- the task model is not reloaded.
#
# openwebui-init/init.py reads this to point OWUI's RAG engine at :8092. Without
# it OWUI embeds in-container, which needs Hugging Face on first use and so
# breaks offline. Changing it invalidates existing embeddings: re-index any
# knowledge base after a change (384 dims for this model).
export EMBEDDING_MODEL="sentence-transformers/all-MiniLM-L6-v2"
# OpenWebUI reads these at STARTUP, before the init container is allowed to run
# (it waits for health), and builds its embedding function from them. Setting
# them only through init.py's API push is too late: the in-container model is
# already loaded by then, and the seed re-import wipes the pushed value on the
# next boot anyway. See the docker-compose.yml comment for the full mechanism.
export RAG_EMBEDDING_ENGINE="openai"
export RAG_EMBEDDING_MODEL="$EMBEDDING_MODEL"
export RAG_OPENAI_API_BASE_URL="http://host.docker.internal:${TASK_MODEL_PORT}/v1"
export RAG_OPENAI_API_KEY="not-needed"
export TASK_MODEL_LOG_FILE="logs/task_model.log"
export TASK_MODEL_LOG_FILE0="logs/task_model_0.log"
export TASK_MODEL_LOG_LEVEL="INFO"
export OWUI_ADMIN_EMAIL="admin@a.a"
export OWUI_ADMIN_PASSWORD="admin"

log_ok()   { printf "\e[32m✓\e[0m $*" >&2; }
log_fail() { printf "\e[31m✗\e[0m $*"; }

mkdir -p logs;
mkdir -p open-webui-data

if [[ ! -f "$ENV_FILE" ]]; then
  log_fail "WARNING: .env file not found at $ENV_FILE. Crate the file and add your HuggingFace token there HF_TOKEN=<your_token>. See https://huggingface.co/docs/hub/security-tokens for more info"
else
  set -a; source "$ENV_FILE"; set +a
fi

# M75 (S20-P19): seconds the teardown waits for the router port to free (default 30). Tests set it short.
RUNSERVER_PORT_WAIT_S="${RUNSERVER_PORT_WAIT_S:-30}"
case "$RUNSERVER_PORT_WAIT_S" in
  *[!0-9]*|0*)
    log_fail "Refusing to start: RUNSERVER_PORT_WAIT_S must be a positive whole number of seconds (got '$RUNSERVER_PORT_WAIT_S').\n"
    exit 1 ;;
esac

# --- Container trust store -------------------------------------------------
# Give the containers the same level of trust this host has. Behind a
# TLS-inspecting proxy the host trusts a corporate CA (normally via
# SSL_CERT_FILE in the shell profile) that a container, trusting only its own
# certifi bundle, does not -- so every HTTPS call from a container fails with
# CERTIFICATE_VERIFY_FAILED. Resolution and the reasons a bad bundle aborts
# rather than degrading are in scripts/resolve_ca_bundle.sh; the mount and the
# container-side variables are in docker-compose.ca.yml.
#
# Nothing declared (the common case) leaves the stack byte-identical to before.
# `set +e` around the capture because `rc=$?` after a failing command
# substitution under `set -e` never runs (AGENTS.md).
set +e
STACK_CA_BUNDLE="$("$(dirname "$0")/scripts/resolve_ca_bundle.sh")"
CA_RC=$?
set -e
if [ $CA_RC -ne 0 ]; then
  log_fail "Refusing to start: the declared CA bundle is unusable (see above).\n"
  exit 1
fi
if [ -n "$STACK_CA_BUNDLE" ]; then
  export STACK_CA_BUNDLE
  # Exported, not passed as -f flags: this script calls `docker compose` from
  # seven places including the cleanup trap, and a missed flag there would tear
  # down a different project than the one it brought up.
  export COMPOSE_FILE="docker-compose.yml:docker-compose.ca.yml"
  log_ok "Mirroring the host CA bundle into the containers.\n"
fi
echo
echo "Syncing submodules..."
# Start the dependency revisions validated and committed by upstream maintenance.
git submodule update --init --recursive

echo "Bootstrapping uv..."
uv sync

echo "Rendering searxng/settings.generated.yml (fills free-tier API keys from .env)..."
uv run python searxng/render_settings.py
log_ok "SearXNG settings rendered.\n"

# Drift guard: client configs (opencode/aider/vscode/zed/OWUI) are GENERATED from
# main_models.yaml by configgen — if main_models.yaml changed without re-running
# `configgen generate`, the checked-in configs are stale. Fail fast (set -e) rather
# than launch clients against an out-of-date model list/sampling.
echo "Checking generated client configs for drift..."
uv run python -m configgen check
TASK_MODEL="$(uv run python -c 'import json; print(json.load(open("openwebui-init/model_settings.json"))["task_model_id"])')"
export TASK_MODEL
log_ok "Client configs match main_models.yaml.\n"

echo "Backing up OpenWebUI data..."
uv run python do_backup.py docker-compose.yml open-webui-data/
log_ok "Backup completed.\n"

# --- Teardown (M51, 2026-09-28) ---------------------------------------------------------------
# Installed BEFORE the first server launches: a TERM during the health waits used to kill only the
# shell (no trap yet) and orphan both servers. Signal traps just `exit`; the EXIT trap does the work.
#
# Why the final `docker compose logs -f` runs in the BACKGROUND with a `wait`: bash (3.2 here) does
# not deliver a trapped signal while it is waiting on a FOREGROUND child — `kill -TERM <this pid>`
# was parked until `logs -f` exited, i.e. never; only Ctrl+C worked because SIGINT hits the whole
# foreground process group. `wait` returns immediately on a trapped signal. (2026-09-28: two shells
# and the router survived TERM, a lean router then failed to bind and an arm ran on the daily driver.)
TASK_MODEL_PID=""; MAIN_MODEL_PID=""; LOGS_PID=""
descendants() {  # all descendants of $1, children first
  local kids; kids="$(pgrep -P "$1" 2>/dev/null || true)"
  for k in $kids; do descendants "$k"; echo "$k"; done
}
kill_tree() {  # TERM root + descendants (uv relays, mlx-serve unloads its worker); escalate to KILL
  local root="$1"; [ -n "$root" ] || return 0
  local all; all="$(descendants "$root") $root"
  for p in $all; do kill -TERM "$p" 2>/dev/null || true; done
  for _ in $(seq 1 100); do
    local live=""; for p in $all; do kill -0 "$p" 2>/dev/null && live="$live $p"; done
    [ -z "$live" ] && return 0
    sleep 0.1
  done
  for p in $live; do kill -KILL "$p" 2>/dev/null || true; done
}
cleanup() {
  trap - EXIT INT TERM
  echo
  echo "Shutting down..."
  { [ -n "$LOGS_PID" ] && kill "$LOGS_PID" && wait "$LOGS_PID"; } 2>/dev/null || true
  kill_tree "$MAIN_MODEL_PID"
  kill_tree "$TASK_MODEL_PID"
  # A signal between `cmd &` and `X_PID=$!` leaves X_PID empty: stop every job still running, or the `wait` hangs (L68).
  for p in $(jobs -p); do kill_tree "$p"; done
  wait 2>/dev/null || true
  docker compose down || true
  for _ in $(seq 1 "$RUNSERVER_PORT_WAIT_S"); do
    [ "$(lsof -nP -iTCP:${MAIN_MODEL_PORT} -sTCP:LISTEN 2>/dev/null | grep -c LISTEN)" = "0" ] && \
      { echo "Cleaned up (:${MAIN_MODEL_PORT} free). Goodbye!"; return 0; }
    sleep 1
  done
  echo "cleanup: :${MAIN_MODEL_PORT} STILL BOUND after ${RUNSERVER_PORT_WAIT_S} s by: $(lsof -nP -iTCP:${MAIN_MODEL_PORT} -sTCP:LISTEN 2>/dev/null | awk 'NR>1{print $1, $2}' | tr '\n' ' ')" >&2
  exit 1
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

# --- APC-off launch boundary ---
# Both servers below inherit this shell's environment. APC (and the serial text APC opt-in) is
# enabled only by these two variables (other APC_* settings cannot enable the manager without
# them), so an inherited value would silently turn it on and break served == measured.
# Unrelated settings are preserved.
unset APC_ENABLED
unset MLX_VLM_SERIAL_TEXT_APC

# --- Start task model server ---
echo "Starting task model (mlx_vlm, ${TASK_MODEL_URL})..."
uv run python -u -m mlx_vlm.server \
  --model $TASK_MODEL \
  --embedding-model $EMBEDDING_MODEL \
  --host $TASK_MODEL_HOST \
  --port $TASK_MODEL_PORT \
  --log-level $TASK_MODEL_LOG_LEVEL \
  --log-file $TASK_MODEL_LOG_FILE \
  ${TASK_MODEL_CAPS:-} --quantized-kv-start 0 &>$TASK_MODEL_LOG_FILE0 &
TASK_MODEL_PID=$!

# --- Start main multi- model server ---
# The shared router serves multiple principals and uses the legacy session cache; APC stays OFF
# here and in the worker it spawns (the APC_* unset guard above the task model). A dedicated
# single-principal worker is started by hand, never through this script: docs/serving-path.md.
# Guarded by benchmark/bench/tests/test_provenance_fingerprint.py::test_runserver_does_NOT_enable_apc.
echo "Starting main model (mlx_vlm, ${MAIN_MODEL_URL})..."
# Cap retained per-conversation KV caches (operator-approved 2026-08-18): with
# kv_prealloc_tokens = cap, each retained session floors at the FULL cap (~4 GB TQ4 at
# 262144), and the default of 8 puts both winners over the 46 GB gate on floors alone —
# measured 58 GB + heavy swap. MLX's memory-limit backstop cannot reclaim these floors
# (they are live referenced arrays, not pool buffers). See D6 audit.
APC_ENABLED=1 MLX_VLM_SERIAL_TEXT_APC=1 APC_DEFAULT_TENANT=m87s3 APC_DISK_ENABLED=0 MLX_VLM_CACHE_SESSION_MAX=2 MLX_SERVE_CONFIG=main_models.yaml uv run mlx-serve start &>logs/main_model.log &
MAIN_MODEL_PID=$!

echo -n "Waiting for main model to be ready..."
spinner='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
i=0
until curl -sf http://localhost:8000/health >/dev/null 2>&1; do
  printf "\r\033[2K  ${spinner:$((i % ${#spinner})):1}  Waiting for main model..."
  i=$((i + 1))
  sleep 0.1
done
log_ok "Main model ready.\n"

echo -n "Waiting for task model to be ready..."
spinner='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
i=0
until curl -sf $TASK_MODEL_URL/health >/dev/null 2>&1; do
  printf "\r\033[2K  ${spinner:$((i % ${#spinner})):1}  Waiting for task model..."
  i=$((i + 1))
  sleep 0.1
done
log_ok "Task model ready.\n"

# No config-file seed (C100, 2026-09-21): OpenWebUI settings are owned by
# openwebui-init/init.py's API calls and the compose environment; the legacy
# nested seed never reached the flat config table (C98).

# --- Start the compose stack (foreground, so script stays alive) ---
docker compose build open-webui-init
docker compose pull --ignore-pull-failures --ignore-buildable
docker compose up -d

echo -n "Waiting for openwebui-init..."

#docker compose logs -f open-webui-init &>logs/open-webui-init.log &
# `|| EXIT_CODE=$?` matters: under `set -e` a nonzero `docker compose wait` would
# abort the script before the check below, so the actionable message never printed
# and a failed init looked like a bare teardown.
EXIT_CODE=0
docker compose wait open-webui-init & WAIT_PID=$!
wait $WAIT_PID || EXIT_CODE=$?
if [ $EXIT_CODE -ne 0 ]; then
  log_fail "OpenWebUI initialization failed (exit $EXIT_CODE). Run 'docker compose logs open-webui-init' — a nonzero exit here also means the task-model routing assertion failed.\n"
  exit 1
fi
log_ok "OpenWebUI initialization completed.\n"

echo -n "Waiting for OpenWebUI to be ready..."
i=0
until curl -sf "${OWUI_URL}/health" >/dev/null 2>&1; do
  printf "\r\033[2K  ${spinner:$((i % ${#spinner})):1}  Waiting for OpenWebUI..."
  i=$((i + 1))
  sleep 0.1
done
log_ok "OpenWebUI ready.\n"

echo "Opening OpenWebUI at ${OWUI_URL} ..."
printf "\nYou can log in with:\n  Email: ${OWUI_ADMIN_EMAIL}\n  Password: ${OWUI_ADMIN_PASSWORD}\n\n"
echo "All services started. Press Ctrl+C to stop."
docker compose logs -f &>logs/compose.log &
LOGS_PID=$!
wait $LOGS_PID || true
