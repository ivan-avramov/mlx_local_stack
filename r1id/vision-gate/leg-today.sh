#!/bin/zsh
# L60: the paired today-arm vision gate (same seeds) for the R1 recertification of Ornith-1.0-35B-mlx-uniform-4bit (C474).
# mlx-vlm 91c32f4b / mlx-serve 1b1c4fe, APC off), the historical 20-image vision gate. After the profile fix round's suites.
set -u
V=${0:A:h}; S=$STACK_REPO; A=$STACK_WORKDIR/r1id/arms2/today; M=Ornith-1.0-35B-mlx-uniform-4bit
st() { echo "$(date -u +%FT%TZ) $*" >> $V/status-today; }
while [ $(grep -c 'checkerfix rc=' $STACK_WORKDIR/fe-stl2/status) -lt 2 ]; do sleep 60; done
while pgrep -f 'claude -p' >/dev/null || pgrep -f pytest >/dev/null || pgrep -f 'bench.local_gate run' >/dev/null; do sleep 60; done
for p in 8000 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "REFUSE :$p busy"; exit 2; }; done
st "START (power $(pmset -g ac | awk '/Wattage/{print $3}') battery $(pmset -g batt | grep -o '[0-9]*%'))"
mkdir -p $A/logs
(cd $A && ./scripts/clean_agent_env.sh zsh -c "set -a; if [[ -f ./.env ]]; then . ./.env; fi; set +a; unset UV_PROJECT UV_PROJECT_ENVIRONMENT VIRTUAL_ENV PYTHONPATH; UV_FROZEN=1 MLX_VLM_CACHE_SESSION_MAX=1 MLX_SERVE_CONFIG=$A/main_models.yaml exec uv run --project . mlx-serve start" > $A/logs/vision_gate_router_today.log 2>&1 &)
for i in {1..60}; do lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && break; sleep 5; done
P=$(lsof -t -nP -iTCP:8000 -sTCP:LISTEN | head -1); [ -n "$P" ] || { st "ABORT: no :8000 listener"; exit 1; }
st "router pid $P cwd $(lsof -a -p $P -d cwd -Fn | sed -n 's/^n//p')"
( while kill -0 $P 2>/dev/null; do echo "$(date -u +%FT%TZ) rows=$(wc -l < $V/ornith-today.jsonl 2>/dev/null || echo 0) power=$(pmset -g ac | awk '/Wattage/{print $3}') batt=$(pmset -g batt | grep -o '[0-9]*%') pytest_beside=$(pgrep -f pytest | wc -l | tr -d ' ')" >> $V/watch-today.log; sleep 300; done ) &
(cd $S && MLX_SERVE_CONFIG=$A/main_models.yaml .venv-bench/bin/python benchmark/vision_gate.py --model $M --out $V/ornith-today.jsonl > $V/run-today.log 2>&1); rc=$?
st "END vision_gate rc=$rc"
(cd $A && ./scripts/stack_stop.sh > $V/stop-today.log 2>&1); sleep 5
lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && st "WARN :8000 still listening after stop" || st ":8000 free"
st "DONE"
