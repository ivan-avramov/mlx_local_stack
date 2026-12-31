#!/bin/zsh
# Part B: five alternating blocks, shipped cache against APC (45 GB, one hot slot), one library (mlx-vlm 3a547429). run.sh <first> <last> [file to wait for a CHAIN1END line in]
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export STACK_WORKDIR PATH="$HOME/.orbstack/bin:$PATH"
W=$STACK_WORKDIR/m87s3; K=$W/B; R=$HOME/ws/mlx_local_stack; V=$(git -C $W/arms/bapc/src/mlx-vlm rev-parse HEAD); S=$(git -C $W/arms/bapc/src/mlx-serve rev-parse HEAD)
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
[ -n "${3:-}" ] && { until grep -q CHAIN1END $3 2>/dev/null; do sleep 15; done; sleep 60; }
cd $R; prev=""
for b in $(seq $1 $2); do
  if (( b % 2 )); then order=(shipped apc); else order=(apc shipped); fi
  for a in $order; do
    [ -n "$prev" ] && [ $prev != $a ] && sleep 640
    X=(); wt=$W/arms/bship; [ $a = apc ] && { X=(--apc-max-hot 1 --apc-memory-limit-gb 45); wt=$W/arms/bapc; }
    st "b$b $a START"
    ./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part speed --arm $a --block $b --arm-worktree $wt --inputs $K/inputs.json \
      --out $K/b$b-$a.json --vlm-pin $V --serve-pin $S $X > $K/b$b-$a.log 2>&1 < /dev/null; rc=$?
    st "b$b $a rc=$rc"; [ $rc -eq 0 ] || { st "PARTBEND rc=$rc"; exit $rc; }
    prev=$a
  done
done
st "PARTBEND rc=0"
