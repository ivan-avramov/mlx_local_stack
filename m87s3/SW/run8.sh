#!/bin/zsh
# After tg1 has ended: the swapped-picture supplement (swap8.py), shipped cache, then APC
set -u
W=$HOME/ws/mlx_local_stack_workdir/m87s3; K=$W/SW; cd $HOME/ws/mlx_local_stack
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
until grep -q SHDONE $K/status; do sleep 10; done; sleep 20
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "port $p in use"; st S8DONE; exit 2; }; done
go() { arm=$1; A=$2; V=$(git -C $A/src/mlx-vlm rev-parse HEAD); S=$(git -C $A/src/mlx-serve rev-parse HEAD); st "swap8-$arm START"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python $K/swap8.py $arm $A $V $S $K/8-$arm.json > $K/8-$arm.log 2>&1 < /dev/null; r=$?; st "swap8-$arm rc=$r"; sleep 20; return $r; }
go legacy $W/arms/d2legacy && go apc $W/D1/arms/r1 && { .venv-bench/bin/python $K/swap8.py judge $K/8-legacy.json $K/8-apc.json $K/8-verdict.json > $K/8-judge.log 2>&1; r=$?; st "swap8-judge rc=$r"; }
st S8DONE
