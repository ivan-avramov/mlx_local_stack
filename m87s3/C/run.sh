#!/bin/zsh
# after part B: read it by its rule; MORE RUNS -> blocks 6-10 and read again; on PASS part C 1 (one, two hot slots) and the shipped arm of C 4
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export STACK_WORKDIR PATH="$HOME/.orbstack/bin:$PATH"
W=$STACK_WORKDIR/m87s3; K=$W/C; R=$HOME/ws/mlx_local_stack; cd $R
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
fin() { st "CEND rc=$1"; exit $1; }
until grep -q CHAIN3END $W/chain3.status; do sleep 15; done
grep -q "CHAIN3END rc=0" $W/chain3.status || { st "part B did not end clean"; fin 1; }
report() { a=(); for b in $(seq 1 $1); do a+=(--run $W/B2/b$b-shipped.json --run $W/B2/b$b-apc.json); done
  .venv-bench/bin/python benchmark/bench/m87_s3_speed.py report $a --out $W/B2/report-$1.json > $W/B2/report-$1.txt 2>&1; }
report 5; rc=$?; st "report at 5: rc=$rc"
if [ $rc -eq 4 ] && grep -q "part B: MORE RUNS" $W/B2/report-5.txt; then
  zsh $W/B2/run.sh 6 10; r=$?; st "blocks 6-10 rc=$r"; [ $r -eq 0 ] || fin $r
  report 10; rc=$?; st "report at 10: rc=$rc"
fi
[ $rc -eq 0 ] || fin $rc
leg() { n=$1; shift; sleep 640; st "$n START"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/bench/m87_s3_speed.py run "$@" --inputs $W/B2/inputs.json --out $K/$n.json --vlm-pin $V --serve-pin $S > $K/$n.log 2>&1 < /dev/null; r=$?
  st "$n rc=$r"; [ $r -eq 0 ] || fin $r; }
V=$(git -C $W/arms/b2apc/src/mlx-vlm rev-parse HEAD); S=$(git -C $W/arms/b2apc/src/mlx-serve rev-parse HEAD)
leg switch-h1 --part switch --arm apc --arm-worktree $W/arms/b2apc --apc-max-hot 1 --apc-memory-limit-gb 45 --pause-s 60
leg switch-h2 --part switch --arm apc --arm-worktree $W/arms/b2apc2 --apc-max-hot 2 --apc-memory-limit-gb 45 --pause-s 60
leg agents-shipped --part agents --arm shipped --arm-worktree $W/arms/b2ship
fin 0
