#!/bin/zsh
# certification legs after C2: D1 (identity, first pick), D2 (stage 2's comparison, five models), A4 (identity with APC off, six models). A leg that fails is named; its own chain stops, the others go on.
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export STACK_WORKDIR PATH="$HOME/.orbstack/bin:$PATH"; unset PYTHONPATH
W=$STACK_WORKDIR/m87s3; K=$W/E; R=$HOME/ws/mlx_local_stack; cd $R
st() { echo "$(date -u +%FT%TZ) $*" >> $K/status; }
free() { for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "port $p in use before $1"; st "EEND rc=2"; exit 2; }; done; }
I=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity); T=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s2_served)
V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed; O=Ornith-1.0-35B-mlx-uniform-4bit; N=$(git -C $W/D1/arms/r1/src/mlx-vlm rev-parse HEAD); S=$(git -C $W/D1/arms/r1/src/mlx-serve rev-parse HEAD)
go() { n=$1; shift; free $n; st "$n START"; "$@" > $K/$n.log 2>&1 < /dev/null; r=$?; st "$n rc=$r"; sleep 10; return $r; }
until grep -q C2END $W/C2/status 2>/dev/null; do sleep 15; done
grep -q "C2END rc=0" $W/C2/status || st "note: C2 did not end clean"
sleep 30
# D1
D=$W/D1; one() { go d1-$1 $I run --apc-candidate --arm $2 --arm-worktree $D/arms/$2 --fixtures $D/fixtures.json --proof $D/proof.json --models $V --out $D/$1.json "${@:3}"; }
if one smoke-today today --limit 1 && one smoke-r1 r1 --limit 1; then
  $I compare --smoke --fixtures $D/fixtures.json --proof $D/proof.json --today $D/smoke-today.json --r1 $D/smoke-r1.json --out $D/smoke-verdict.json > $K/d1-smoke-compare.log 2>&1; r=$?; st "d1-smoke-compare rc=$r"
  if [ $r -eq 7 ] && one today today && one r1 r1; then
    $I compare --fixtures $D/fixtures.json --proof $D/proof.json --today $D/today.json --r1 $D/r1.json --out $D/verdict.json > $K/d1-compare.log 2>&1; st "d1-compare rc=$?"
  fi
fi
st "D1END"
# D2
D=$W/D2; A=(--arm-worktree $W/D1/arms/r1 --vlm-pin $N --serve-pin $S --apc-max-hot 1 --apc-memory-limit-gb 45)
for m in $V $O Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit; do
  Q=$D/$m.sched.json; old=(); case $m in
    $V) L=$STACK_WORKDIR/m87s2/runs/p2/legacy-v.json; old=(--old $STACK_WORKDIR/m87s2/runs/p2/old-v.json);;
    $O) L=$STACK_WORKDIR/m87s2/runs/p2/legacy-ornith.json; old=(--old $STACK_WORKDIR/m87s2/runs/p2/old-ornith.json);;
    *) L=$D/legacy-$m.json; go d2-legacy-$m $T run --arm legacy --arm-worktree $W/arms/d2legacy --model $m --schedule $Q --out $L || continue
       if [[ $m != NVIDIA* ]]; then go d2-old-$m $T run --arm old --arm-worktree $W/arms/d2old --model $m --schedule $Q --cases image_swap --out $D/old-$m.json || continue; old=(--old $D/old-$m.json); fi;;
  esac
  go d2-wit-$m $T run --arm apc --witness --model $m --schedule $Q $A --out $D/wit-$m.json || continue
  go d2-apc-$m $T run --arm apc --model $m --schedule $Q $A --out $D/apc-$m.json || continue
  go d2-cold-$m $T run --arm apc-cold --model $m --schedule $Q $A --out $D/cold-$m.json || continue
  $T compare --schedule $Q --legacy $L --apc $D/apc-$m.json --apc-cold $D/cold-$m.json $old --out $D/parity-$m.json > $K/d2-parity-$m.log 2>&1; st "d2-parity-$m rc=$?"
  $T witness-verdict --schedule $Q --witnessed $D/wit-$m.json --apc $D/apc-$m.json --out $D/restores-$m.json > $K/d2-restores-$m.log 2>&1; st "d2-restores-$m rc=$?"
done
st "D2END"
# A4
D=$W/A4; X=(); Y=(); ok=1
for m in $V Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit $O NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit mlx-community/Qwen2.5-1.5B-Instruct-4bit; do n=${m:t}
  for a in today r1-m87s3; do go a4-$a-$n $I run --arm $a --arm-worktree $D/arms/$a --fixtures $D/fixtures.json --proof $D/proof.json --models "$m" --out $D/$a-$n.json || ok=0; done
  X+=($D/today-$n.json); Y+=($D/r1-m87s3-$n.json)
done
[ $ok = 1 ] && { $I compare --fixtures $D/fixtures.json --proof $D/proof.json --today $X --r1 $Y --out $D/verdict.json > $K/a4-compare.log 2>&1; st "a4-compare rc=$?"; }
st "EEND rc=0"
