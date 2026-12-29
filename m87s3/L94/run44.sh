#!/bin/zsh
# L94: on the repaired library at 42, the peak of one 255K chat and D 2 (own schedules and references) for the two models whose charge changed
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export PATH="$HOME/.orbstack/bin:$PATH" STACK_WORKDIR
W=$STACK_WORKDIR/m87s3; D=$W/D2; E=$W/L94; A=$W/D1/arms/r1; V=$(git -C $A/src/mlx-vlm rev-parse HEAD); S=$(git -C $A/src/mlx-serve rev-parse HEAD); cd $HOME/ws/mlx_local_stack
st() { echo "$(date -u +%FT%TZ) $*" >> $E/status; }
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "port $p in use"; st L94END; exit 2; }; done
st "START arm $(git -C $A rev-parse --short HEAD) lib $V"
run() { n=$1; shift; st "$n START"; ./scripts/clean_agent_env.sh "$@" > $E/$n.log 2>&1 < /dev/null; r=$?; st "$n rc=$r"; sleep 20; return $r; }
T=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s2_served); X=(--arm-worktree $A --vlm-pin $V --serve-pin $S --apc-max-hot 1 --apc-memory-limit-gb 42)
for m in Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit; do Q=$D/$m.sched.json
  run wit-$m $T run --arm apc --witness --model $m --schedule $Q $X --out $E/wit-$m.json || continue
  run apc-$m $T run --arm apc --model $m --schedule $Q $X --out $E/apc-$m.json || continue
  run cold-$m $T run --arm apc-cold --model $m --schedule $Q $X --out $E/cold-$m.json || continue
  $T compare --schedule $Q --legacy $D/legacy-$m.json --apc $E/apc-$m.json --apc-cold $E/cold-$m.json --old $D/old-$m.json --out $E/parity-$m.json > $E/parity-$m.log 2>&1; st "parity-$m rc=$?"
  $T witness-verdict --schedule $Q --witnessed $E/wit-$m.json --apc $E/apc-$m.json --out $E/restores-$m.json > $E/restores-$m.log 2>&1; st "restores-$m rc=$?"
done
for m in Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit; do run peak-$m env PYTHONPATH=benchmark .venv-bench/bin/python $W/C42/peak255.py $m $A 42 $E/peak-$m.json $V $S; done
st L94END
