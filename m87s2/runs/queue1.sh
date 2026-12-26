#!/bin/zsh
# trial of the instrument: old arm on Ornith, then legacy on V; a failure stops the queue
cd $STACK_WORKDIR/m87s2
go() { n=$1; shift; python3 run-arm.py smoke/$n $STACK_WORKDIR/m87s2/instr-check run "$@" --out $STACK_WORKDIR/m87s2/runs/smoke/$n.json; until grep -q END $STACK_WORKDIR/m87s2/runs/smoke/$n.status; do sleep 5; done; tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status; tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status | grep -q 'rc=0' }
go old-ornith --arm old --arm-worktree $STACK_WORKDIR/m87s2/arms/old --model Ornith-1.0-35B-mlx-uniform-4bit --schedule $STACK_WORKDIR/m87s2/runs/smoke/ornith.json && go legacy-v --arm legacy --arm-worktree $STACK_WORKDIR/m87s2/arms/legacy --model Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed --schedule $STACK_WORKDIR/m87s2/runs/smoke/v.json
echo "ALLDONE rc=$?"
