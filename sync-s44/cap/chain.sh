#!/bin/zsh
# C484: paired 16K / 240K memory and speed check of Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed, forks in service (today) vs
# synced forks (r1), after identity and the repeated mlx-vlm gate. Same seed, fixed decode carrier, ten idle minutes before each arm.
set -u
K=$STACK_WORKDIR/sync-s44/cap; S=$STACK_REPO; R=$STACK_WORKDIR/r1id; W=$STACK_WORKDIR/sync-s44; M=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
while ! grep -q "DONE" $W/vlmgate2.status 2>/dev/null; do sleep 20; done
grep -q "CERT3 DONE" $R/cert3/status || { st "STOP: identity did not finish"; exit 2; }
[ -f $K/HOLD ] && { st "STOP: HOLD"; exit 2; }
for arm in today r1; do
  A=$R/arms4/$arm; mkdir -p $A/logs; sleep 600
  for p in 8000 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "REFUSE $arm: :$p busy"; exit 2; }; done
  pgrep -f pytest >/dev/null && st "NOTE $arm: a pytest process is running beside"
  w=$(pmset -g ac | awk '/Wattage/{print $3}'); st "START $arm (power $w battery $(pmset -g batt | grep -o '[0-9]*%'))"
  [ "$w" = 140W ] || { st "STOP: not on 140 W"; exit 2; }
  (cd $A && ./scripts/clean_agent_env.sh zsh -c "set -a; if [[ -f ./.env ]]; then . ./.env; fi; set +a; unset UV_PROJECT UV_PROJECT_ENVIRONMENT VIRTUAL_ENV PYTHONPATH; UV_FROZEN=1 MLX_VLM_CACHE_SESSION_MAX=1 MLX_SERVE_CONFIG=$A/main_models.yaml exec uv run --project . mlx-serve start" > $A/logs/cap_router.log 2>&1 &)
  for i in {1..60}; do lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && break; sleep 5; done
  P=$(lsof -t -nP -iTCP:8000 -sTCP:LISTEN | head -1); [ -n "$P" ] || { st "ABORT $arm: no :8000 listener"; exit 1; }
  st "router pid $P cwd $(lsof -a -p $P -d cwd -Fn | sed -n 's/^n//p')"
  ( while kill -0 $P 2>/dev/null; do echo "$(date -u +%FT%TZ) $arm power=$(pmset -g ac | awk '/Wattage/{print $3}') batt=$(pmset -g batt | grep -o '[0-9]*%') pytest=$(pgrep -f pytest | wc -l | tr -d ' ')" >> $K/watch.log; sleep 60; done ) &
  (cd $S/benchmark && MLX_SERVE_CONFIG=$A/main_models.yaml MLX_BENCH_SESSION_PREFIX=c484-$arm ../.venv-bench/bin/python -m bench.run_capacity --model $M --grid 16384,240000 --sampling-profile deployed --seed 484 --p475-strict --out-tag c484-$arm --out-dir $K > $K/run-$arm.log 2>&1); rc=$?
  st "END $arm rc=$rc"
  (cd $A && ./scripts/stack_stop.sh > $K/stop-$arm.log 2>&1); sleep 5
  lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 && { st "STOP: :8000 still listening"; exit 1; }
  [ $rc = 0 ] || { st "STOP after $arm"; exit $rc; }
done
st "CAP DONE"
