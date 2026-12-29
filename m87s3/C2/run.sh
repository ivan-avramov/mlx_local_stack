#!/bin/zsh
# after C: the subagents on APC (one hot slot, 45 GB), then stage 2's four 255K chats at the same setting
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export STACK_WORKDIR PATH="$HOME/.orbstack/bin:$PATH"
W=$STACK_WORKDIR/m87s3; K=$W/C2; R=$HOME/ws/mlx_local_stack; cd $R
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
fin() { st "C2END rc=$1"; exit $1; }
until grep -q CEND $W/C/status; do sleep 15; done
grep -q "CEND rc=0" $W/C/status || { st "C did not end clean"; fin 1; }
V=$(git -C $W/arms/b2apc/src/mlx-vlm rev-parse HEAD); S=$(git -C $W/arms/b2apc/src/mlx-serve rev-parse HEAD)
sleep 640; st "agents-apc START"
./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part agents --arm apc --arm-worktree $W/arms/b2apc --apc-max-hot 1 --apc-memory-limit-gb 45 --inputs $W/B2/inputs.json --out $K/agents-apc.json --vlm-pin $V --serve-pin $S > $K/agents-apc.log 2>&1 < /dev/null; r=$?
st "agents-apc rc=$r"; [ $r -eq 0 ] || fin $r
sleep 60; st "capacity-h1 START"
./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/bench/m87_s2_served.py capacity --capacity $K/capacity.json --arm-worktree $W/arms/b2apc --apc-max-hot 1 --apc-memory-limit-gb 45 --out $K/capacity-h1.json --vlm-pin $V --serve-pin $S > $K/capacity-h1.log 2>&1 < /dev/null; r=$?
st "capacity-h1 rc=$r"; fin $r
