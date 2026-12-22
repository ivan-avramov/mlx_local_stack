#!/bin/zsh
# Diagnostic contact smokes (--limit 1, v0.3.1 instrument, never a certification) of the other five served models, both arms.
set -u
R=${0:A:h}; S=$STACK_REPO; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
I=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity)
for m in Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit Ornith-1.0-35B-mlx-uniform-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit mlx-community/Qwen2.5-1.5B-Instruct-4bit; do
  n=${m:t}
  for arm in today r1; do
    for p in 8000 8092; do if lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1; then st "REFUSE smoke-$arm-$n: :$p busy"; exit 2; fi; done
    st "START smoke-$arm-$n (power $(pmset -g ac | awk '/Wattage/{print $3}') battery $(pmset -g batt | grep -o '[0-9]*%'))"
    $I run --arm $arm --arm-worktree $R/arms/$arm --fixtures $R/fixtures.json --proof $R/proof.json --out $R/smoke-$arm-$n.json --models $m --limit 1 > $R/smoke-$arm-$n.log 2>&1
    st "END smoke-$arm-$n rc=$?"
  done
  $I compare --fixtures $R/fixtures.json --proof $R/proof.json --today $R/smoke-today-$n.json --r1 $R/smoke-r1-$n.json --out $R/smoke-verdict-$n.json --smoke > $R/smoke-compare-$n.log 2>&1
  st "END smoke-compare-$n rc=$? (diagnostic)"
done
st "SMOKE3 DONE"
