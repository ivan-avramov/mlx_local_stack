#!/bin/zsh
# leg.sh <arm worktree name> <tag>: one served leg of the A3 client with APC on; diagnostic
set -u
A=$1; TAG=$2; X=${3:-}; K=$HOME/ws/mlx_local_stack_workdir/m87s3/A3; S=$HOME/ws/mlx_local_stack_workdir/m87s3/arms/$A; M=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed; cd $S
unset CLAUDE_CODE_CHILD_NOTES_DIR
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $TAG $*" >> $K/status; }
gpu() { ioreg -r -d1 -c IOAccelerator -w0 | grep -o '"Device Utilization %"=[0-9]*' | cut -d= -f2; }
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "STOP: :$p busy"; st LEGEND; exit 2; }; done
s=0; for i in {1..20}; do s=$((s + $(gpu))); sleep 1; done
w=$(pmset -g ac | awk '/Wattage/{print $3}'); st "START arm $(git rev-parse --short HEAD) mlx-vlm $(git -C src/mlx-vlm rev-parse --short HEAD) idle gpu $((s/20))% power $w battery $(pmset -g batt | grep -o '[0-9]*%') macos $(sw_vers -productVersion) $(sw_vers -buildVersion)"
[ $((s/20)) -le 5 ] && [ "$w" = 140W ] || { st "STOP: gpu or power"; st LEGEND; exit 2; }
mkdir -p logs; LOG=${TMPDIR:-/tmp}/mlx-manager-logs/$M.log; mkdir -p ${LOG:h}; : >> $LOG
(./scripts/clean_agent_env.sh zsh -c "set -a; if [[ -f ./.env ]]; then . ./.env; fi; set +a; unset UV_PROJECT UV_PROJECT_ENVIRONMENT VIRTUAL_ENV PYTHONPATH; UV_FROZEN=1 MLX_VLM_CACHE_SESSION_MAX=1 APC_ENABLED=1 MLX_VLM_SERIAL_TEXT_APC=1 APC_DEFAULT_TENANT=m87s2 APC_DISK_ENABLED=0 MLX_SERVE_CONFIG=$S/main_models.yaml exec uv run --project . mlx-serve start" > $K/router-$TAG.log 2>&1 &)
for i in {1..60}; do lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && break; sleep 5; done
P=$(lsof -t -nP -iTCP:8000 -sTCP:LISTEN | head -1); [ -n "$P" ] || { st "ABORT: no :8000 listener"; st LEGEND; exit 1; }
st "router cwd $(lsof -a -p $P -d cwd -Fn | sed -n 's/^n//p' | sed "s#$HOME#~#")"
O=$(stat -f %z $LOG)
.venv-bench/bin/python $K/client.py $K/rows-$TAG.json $HOME/ws/mlx_local_stack/docs/lab-notebook.md $LOG $X > $K/run-$TAG.log 2>&1; rc=$?
tail -c +$((O+1)) $LOG > $K/worker-$TAG.log
W=$(lsof -t -nP -iTCP:8091 -sTCP:LISTEN | head -1); [ -n "$W" ] && ps -o command= -p $W | tr ' ' '\n' | grep -A1 -E '^--(model|draft-kind|apc|max-kv|kv-)' | paste -sd' ' - | sed "s#$HOME#~#g" > $K/argv-$TAG.txt
st "END client rc=$rc"; ./scripts/stack_stop.sh > $K/stop-$TAG.log 2>&1; sleep 3
lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && { st "STOP: :8000 still listening"; st LEGEND; exit 1; }
st "LEG DONE rc=$rc"; st LEGEND; exit $rc
