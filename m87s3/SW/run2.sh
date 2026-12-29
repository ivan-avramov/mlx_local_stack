#!/bin/zsh
# After the swapped-picture supplement: the shared-system-prompt supplement (shared5.py), APC
set -u
W=$HOME/ws/mlx_local_stack_workdir/m87s3; K=$W/SW; A=$W/D1/arms/r1; cd $HOME/ws/mlx_local_stack
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
until grep -q SWDONE $K/status 2>/dev/null; do sleep 30; done; sleep 30
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "port $p in use"; st SHDONE; exit 2; }; done
V=$(git -C $A/src/mlx-vlm rev-parse HEAD); S=$(git -C $A/src/mlx-serve rev-parse HEAD); st "shared5 START"
./scripts/clean_agent_env.sh .venv-bench/bin/python $K/shared5.py run $A $V $S $K/shared5.json > $K/shared5.log 2>&1 < /dev/null; r=$?; st "shared5 rc=$r"
[ $r -eq 0 ] && { .venv-bench/bin/python $K/shared5.py judge $K/shared5.json $K/shared5-verdict.json > $K/shared5-judge.log 2>&1; r=$?; st "shared5-judge rc=$r"; }
st SHDONE
