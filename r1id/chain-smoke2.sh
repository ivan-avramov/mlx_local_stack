#!/bin/zsh
# Contact smoke of the r1 arm after smoke-today (old instrument; diagnostic only, the full run waits for fix round 2).
set -u
R=${0:A:h}; S=$STACK_REPO; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
while kill -0 85967 2>/dev/null; do sleep 30; done
st "END smoke-today (orphaned leg) exit-unknown; record: $(ls $R/smoke-today.json* 2>/dev/null | tr '\n' ' ')"
for p in 8000 8092; do if lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1; then st "REFUSE smoke-r1: :$p busy"; exit 2; fi; done
V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
st "START smoke-r1 (power $(pmset -g ac | awk '/Wattage/{print $3}') battery $(pmset -g batt | grep -o '[0-9]*%'))"
env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity run --arm r1 --arm-worktree $R/arms/r1 --fixtures $R/fixtures.json --proof $R/proof.json --out $R/smoke-r1.json --models $V --limit 1 > $R/smoke-r1.log 2>&1
st "END smoke-r1 rc=$?"
env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity compare --fixtures $R/fixtures.json --proof $R/proof.json --today $R/smoke-today.json --r1 $R/smoke-r1.json --out $R/smoke-verdict.json --smoke > $R/smoke-compare.log 2>&1
st "END smoke-compare rc=$? (diagnostic)"; st "SMOKE2 DONE"
