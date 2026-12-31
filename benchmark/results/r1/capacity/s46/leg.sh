#!/bin/zsh
# L81: one 16K / 240K cold prefill on the stack as shipped (main checkout), same instrument, seed and carrier as r1/capacity/s44.
# usage: leg.sh <tag>
set -u
TAG=$1; W=$HOME/ws/mlx_local_stack_workdir; K=$W/l81; S=$HOME/ws/mlx_local_stack; M=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed; cd $S
unset CLAUDE_CODE_CHILD_NOTES_DIR
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $TAG $*" >> $K/status; }
gpu() { ioreg -r -d1 -c IOAccelerator -w0 | grep -o '"Device Utilization %"=[0-9]*' | cut -d= -f2; }
agents() { ps -Ao pcpu,comm | awk '/threatlocker/{t+=$1} /zdpd|zdpesd/{z+=$1} /WindowServer/{w+=$1} /mds|mdworker/{m+=$1} /\/find$|^ *[0-9.]+ find$/{f+=$1} END{printf "threatlocker=%s zscaler=%s windowserver=%s spotlight=%s find=%s",t,z,w,m,f}'; }
sleep 120
for p in 8000 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "STOP: :$p busy"; exit 2; }; done
n=0; s=0; for i in {1..20}; do s=$((s + $(gpu))); n=$((n+1)); sleep 1; done
st "idle gpu mean $((s/n))% macos $(sw_vers -productVersion) $(sw_vers -buildVersion) boot $(sysctl -n kern.boottime | sed 's/.*} //') $(agents)"
[ $((s/n)) -le 5 ] || { st "STOP: idle gpu above 5%"; exit 2; }
w=$(pmset -g ac | awk '/Wattage/{print $3}'); st "START $(git rev-parse --short HEAD) mlx-vlm $(git -C src/mlx-vlm rev-parse --short HEAD) (power $w battery $(pmset -g batt | grep -o '[0-9]*%'))"
[ "$w" = 140W ] || { st "STOP: not on 140 W"; exit 2; }
mkdir -p logs
(./scripts/clean_agent_env.sh zsh -c "set -a; if [[ -f ./.env ]]; then . ./.env; fi; set +a; unset UV_PROJECT UV_PROJECT_ENVIRONMENT VIRTUAL_ENV PYTHONPATH; UV_FROZEN=1 MLX_VLM_CACHE_SESSION_MAX=1 MLX_SERVE_CONFIG=$S/main_models.yaml exec uv run --project . mlx-serve start" > $K/router-$TAG.log 2>&1 &)
for i in {1..60}; do lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && break; sleep 5; done
P=$(lsof -t -nP -iTCP:8000 -sTCP:LISTEN | head -1); [ -n "$P" ] || { st "ABORT: no :8000 listener"; exit 1; }
st "router pid $P cwd $(lsof -a -p $P -d cwd -Fn | sed -n 's/^n//p')"
( while kill -0 $P 2>/dev/null; do echo "$(date -u +%FT%TZ) $TAG power=$(pmset -g ac | awk '/Wattage/{print $3}') batt=$(pmset -g batt | grep -o '[0-9]*%') gpu=$(gpu) $(agents)" >> $K/watch.log; sleep 60; done ) &
(cd $S/benchmark && MLX_SERVE_CONFIG=$S/main_models.yaml MLX_BENCH_SESSION_PREFIX=$TAG ../.venv-bench/bin/python -m bench.run_capacity --model $M --grid 16384,240000 --sampling-profile deployed --seed 484 --p475-strict --out-tag $TAG --out-dir $K > $K/run-$TAG.log 2>&1); rc=$?
st "END rc=$rc"
./scripts/stack_stop.sh > $K/stop-$TAG.log 2>&1; sleep 3
lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && { st "STOP: :8000 still listening"; exit 1; }
st "LEG DONE rc=$rc"; exit $rc
