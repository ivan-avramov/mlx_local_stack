#!/bin/zsh
# R1 served identity (spec v0.3.1, C468 (3), C473): V smoke (--limit 1, both arms) -> compare --smoke; on 0/6 the full run,
# model-major (today then r1 per model). Identity legs: CPU suites may run beside (C469), recorded by the instrument's ticks.
set -u
R=${0:A:h}; S=$STACK_REPO; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
export PATH="$PATH:$HOME/.orbstack/bin"
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
I=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity)
leg() {   # leg <name> <arm> <models> [extra...]
  local name=$1 arm=$2 models=$3; shift 3
  if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 || lsof -nP -iTCP:8092 -sTCP:LISTEN >/dev/null 2>&1; then st "REFUSE $name: port busy"; exit 2; fi
  st "START $name (power $(pmset -g ac | awk '/Wattage/{print $3}') battery $(pmset -g batt | grep -o '[0-9]*%'))"
  $I run --arm $arm --arm-worktree $R/arms/$arm --fixtures $R/fixtures.json --proof $R/proof.json --out $R/$name.json --models "$models" "$@" > $R/$name.log 2>&1
  local rc=$?; st "END $name rc=$rc"; [ $rc = 0 ] || { st "STOP after $name"; exit $rc; }
}
V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
leg smoke-today today $V --limit 1
leg smoke-r1 r1 $V --limit 1
$I compare --fixtures $R/fixtures.json --proof $R/proof.json --today $R/smoke-today.json --r1 $R/smoke-r1.json --out $R/smoke-verdict.json --smoke > $R/smoke-compare.log 2>&1; rc=$?
st "END smoke-compare rc=$rc"; case $rc in 0|6) ;; *) st "STOP: smoke compare rc=$rc (designer looks)"; exit $rc;; esac
T=(); X=()
for m in $V Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit Ornith-1.0-35B-mlx-uniform-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit mlx-community/Qwen2.5-1.5B-Instruct-4bit; do
  n=${m:t}; leg full-today-$n today $m; leg full-r1-$n r1 $m
  T+=($R/full-today-$n.json); X+=($R/full-r1-$n.json)
done
$I compare --fixtures $R/fixtures.json --proof $R/proof.json --today $T --r1 $X --out $R/verdict.json > $R/compare.log 2>&1
st "END compare rc=$?"; st "CHAIN DONE"
