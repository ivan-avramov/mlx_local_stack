#!/bin/zsh
# after queue12: criterion 5, served identity with APC off (spec s42-r1-served-identity v0.4.4), all six models, both arms
W=$STACK_WORKDIR/m87s2; S=$STACK_REPO; O=$W/off; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
I=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity)
say() { echo "$(date -u +%FT%TZ) $*"; }
until grep -q ALLDONE $W/runs/queue12.log; do sleep 15; done
until grep -q "END" $O/prep.status 2>/dev/null; do sleep 15; done
grep -q "END freeze rc=0" $O/prep.status || { say "ALLDONE no fixtures"; exit 2; }
leg() { local name=$1 arm=$2 m=$3; shift 3
  for p in 8000 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { say "ALLDONE port $p in use before $name"; exit 2; }; done
  say "START $name"
  $I run --arm $arm --arm-worktree $O/arms/$arm --fixtures $O/fixtures.json --proof $O/proof.json --out $O/$name.json --models "$m" "$@" > $O/$name.log 2>&1
  local rc=$?; say "END $name rc=$rc"; [ $rc = 0 ] || { say "ALLDONE stopped after $name"; exit $rc; } }
M=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed; N=r1-m87s2
leg smoke-today today $M --limit 1; leg smoke-new $N $M --limit 1
$I compare --fixtures $O/fixtures.json --proof $O/proof.json --today $O/smoke-today.json --r1 $O/smoke-new.json --out $O/smoke-verdict.json --smoke > $O/smoke-compare.log 2>&1; rc=$?
say "END smoke-compare rc=$rc"; [ $rc = 7 ] || { say "ALLDONE smoke compare rc=$rc (expected 7)"; exit $rc; }
T=(); X=()
for m in $M Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit Ornith-1.0-35B-mlx-uniform-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit mlx-community/Qwen2.5-1.5B-Instruct-4bit; do
  n=${m:t}; leg today-$n today $m; leg new-$n $N $m; T+=($O/today-$n.json); X+=($O/new-$n.json)
done
$I compare --fixtures $O/fixtures.json --proof $O/proof.json --today $T --r1 $X --out $O/verdict.json > $O/compare.log 2>&1
say "END compare rc=$?"; say ALLDONE
