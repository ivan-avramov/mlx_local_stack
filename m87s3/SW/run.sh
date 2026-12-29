#!/bin/zsh
# After tg1 has ended: the swapped-picture supplement (swap3.py), shipped cache, then APC
set -u
W=$HOME/ws/mlx_local_stack_workdir/m87s3; K=$W/SW; cd $HOME/ws/mlx_local_stack
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
until grep -q ALLDONE $W/D3/run.status; do sleep 30; done; sleep 60
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "port $p in use"; st SWDONE; exit 2; }; done
go() { arm=$1; A=$2; V=$(git -C $A/src/mlx-vlm rev-parse HEAD); S=$(git -C $A/src/mlx-serve rev-parse HEAD); st "$arm START"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python $K/swap3.py $arm $A $V $S $K/$arm.json > $K/$arm.log 2>&1 < /dev/null; r=$?; st "$arm rc=$r"; sleep 20; return $r; }
go legacy $W/arms/d2legacy && go apc $W/D1/arms/r1 && { .venv-bench/bin/python $K/swap3.py judge $K/legacy.json $K/apc.json $K/verdict.json > $K/judge.log 2>&1; r=$?; st "judge rc=$r"; }
st SWDONE
