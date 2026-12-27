#!/bin/zsh
# R6 diagnostic: is the 1 GiB allocator limit why APC reads a cold 16K prompt slower? run.sh <sweep> <arm...>; 640 s idle before every arm
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export STACK_WORKDIR PATH="$HOME/.orbstack/bin:$PATH"
W=$STACK_WORKDIR/m87s3; K=$W/R6; R=$HOME/ws/mlx_local_stack; n=$1; shift
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
cd $R
for d in "$@"; do
  sleep 640
  wt=$W/arms/$d; V=$(git -C $wt/src/mlx-vlm rev-parse HEAD); S=$(git -C $wt/src/mlx-serve rev-parse HEAD)
  a=shipped; X=(); case $d in bapc|dapc*) a=apc; X=(--apc-max-hot 1 --apc-memory-limit-gb 45);; esac
  mkdir -p $K/$n-$d; st "$n $d START"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python $K/run16k.py $R/benchmark run --part speed --arm $a --block 1 --reps 6 --control r6diag --arm-worktree $wt --inputs $W/B/inputs.json --out $K/$n-$d/r.json --vlm-pin $V --serve-pin $S $X > $K/$n-$d.log 2>&1 < /dev/null; rc=$?
  st "$n $d rc=$rc"; [ $rc -eq 0 ] || { st "R6END rc=$rc"; exit $rc; }
done
st "$n R6END rc=0"
