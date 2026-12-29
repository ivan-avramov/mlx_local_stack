#!/bin/zsh
# After A 4, all on the final library at limit 42: C 4 and C 2 again (C511); the real peak of one 255K chat per model; D 2 for the models whose charge changed (C510); then D 3: tg1, shipped arm, then APC arm
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export PATH="$HOME/.orbstack/bin:$PATH" STACK_WORKDIR
W=$STACK_WORKDIR/m87s3; K=$W/D3; M=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed; CORE=f2729b138073ab4678ee66238ff11f9e416752f3
P=48e4dd55c68c1f69bf04025cde3a4a40c9122caae77322860abc4976d5b35873
st() { echo "$(date -u +%FT%TZ) $*" >> $K/run.status; }
until grep -q EEND $W/E/status 2>/dev/null; do sleep 20; done; sleep 60
# C511: the subagents and the four 255K chats once more at the new limit, before tg1
( L=$W/C42; cd $HOME/ws/mlx_local_stack; B=$W/arms/b2apc; V=$(git -C $B/src/mlx-vlm rev-parse HEAD); S=$(git -C $B/src/mlx-serve rev-parse HEAD); lim=(--arm-worktree $B --apc-max-hot 1 --apc-memory-limit-gb 42 --vlm-pin $V --serve-pin $S)
  sleep 580; st "c42-agents START $(git -C $B rev-parse --short HEAD)"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/bench/m87_s3_speed.py run --part agents --arm apc $lim --inputs $W/B2/inputs.json --out $L/agents-apc.json > $L/agents-apc.log 2>&1 < /dev/null; st "c42-agents rc=$?"
  sleep 60; st "c42-capacity START"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/bench/m87_s2_served.py capacity --capacity $L/capacity.json $lim --out $L/capacity-h1.json > $L/capacity-h1.log 2>&1 < /dev/null; st "c42-capacity rc=$?"; sleep 60 )
( D=$W/D2; E=$W/D2b; A=$W/D1/arms/r1; V=$(git -C $A/src/mlx-vlm rev-parse HEAD); S=$(git -C $A/src/mlx-serve rev-parse HEAD); cd $HOME/ws/mlx_local_stack; O=Ornith-1.0-35B-mlx-uniform-4bit
  ms=(Qwen3.6-27B-Opus-Distill-OptiQ-4bit Qwen3.8-27B-mlx-uniform-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit $O)
  run() { n=$1; shift; st "$n START"; ./scripts/clean_agent_env.sh "$@" > $E/$n.log 2>&1 < /dev/null; r=$?; st "$n rc=$r"; sleep 20; return $r; }
  for m in $ms $M; do run peak-$m env PYTHONPATH=benchmark .venv-bench/bin/python $W/C42/peak255.py $m $A 42 $E/peak-$m.json $V $S; done
  T=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s2_served); X=(--arm-worktree $A --vlm-pin $V --serve-pin $S --apc-max-hot 1 --apc-memory-limit-gb 42)
  for m in $ms; do Q=$D/$m.sched.json; old=(--old $D/old-$m.json); L=$D/legacy-$m.json
    [ $m = $O ] && { L=$STACK_WORKDIR/m87s2/runs/p2/legacy-ornith.json; old=(--old $STACK_WORKDIR/m87s2/runs/p2/old-ornith.json); }; [[ $m = NVIDIA* ]] && old=()
    run wit-$m $T run --arm apc --witness --model $m --schedule $Q $X --out $E/wit-$m.json || continue
    run apc-$m $T run --arm apc --model $m --schedule $Q $X --out $E/apc-$m.json || continue
    run cold-$m $T run --arm apc-cold --model $m --schedule $Q $X --out $E/cold-$m.json || continue
    $T compare --schedule $Q --legacy $L --apc $E/apc-$m.json --apc-cold $E/cold-$m.json $old --out $E/parity-$m.json > $E/parity-$m.log 2>&1; st "parity-$m rc=$?"
    $T witness-verdict --schedule $Q --witnessed $E/wit-$m.json --apc $E/apc-$m.json --out $E/restores-$m.json > $E/restores-$m.log 2>&1; st "restores-$m rc=$?"
  done; st D2BEND )
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "port $p in use"; st ALLDONE; exit 2; }; done
for k in parity restores; do grep -q "d2-$k-$M rc=0" $W/E/status || { st "NOT STARTED: d2-$k of the first pick is not PASS"; st ALLDONE; exit 3; }; done
st START
for c in shipped apc; do
  A=b2ship; X=(--one-item-per-invocation); [ $c = apc ] && { A=b2apc; X=(); }
  [ $c = apc ] && ! { grep -q "c42-agents rc=0" $K/run.status && grep -q "c42-capacity rc=0" $K/run.status; } && { st "APC HALF WAITS for D3/apc-go (a repeat at 42 did not pass)"; until [ -e $K/apc-go ]; do sleep 30; done; }
  cd $W/arms/$A; st "$c START $(git rev-parse --short HEAD)"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/chains/c147/run_tg1_chain.py chain s1 s2 reload --models $M --predictor mtp --cache $c $X \
    --probe-code-sha $P --frozen-prompt-date 'Sun Dec 27 2026' --campaign-core $CORE --out-root $W/tg1-$c-long > $K/long-chain-$c.out 2>&1 < /dev/null; rc=$?
  st "$c chain rc=$rc"; [ $rc -eq 0 ] || { st ALLDONE; exit $rc; }
  PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s3_tg1 check --root $W/tg1-$c-long --cache $c > $K/long-check-$c.out 2>&1; rc=$?
  st "$c check rc=$rc"
done
PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s3_tg1 compare --shipped $W/tg1-shipped-long --apc $W/tg1-apc-long --out $K/long-compare.json \
  --stack-commit $(git -C $W/arms/b2ship rev-parse HEAD):$(git -C $W/arms/b2apc rev-parse HEAD) > $K/long-compare.out 2>&1; st "compare rc=$?"
st ALLDONE
