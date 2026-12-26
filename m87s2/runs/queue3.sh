#!/bin/zsh
# trial: the picture swapped in the history, thinking off, old arm, both models
cd $STACK_WORKDIR/m87s2
until grep -q ALLDONE runs/queue2.log; do sleep 3; done
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
go() { n=$1; shift; python3 run-arm.py smoke/$n $STACK_WORKDIR/m87s2/instr-check run "$@" --out $STACK_WORKDIR/m87s2/runs/smoke/$n.json; until grep -q END $STACK_WORKDIR/m87s2/runs/smoke/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status)"; tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status | grep -q 'rc=0' }
go swaphist-old-ornith --arm old --arm-worktree $STACK_WORKDIR/m87s2/arms/old --model $O --schedule $STACK_WORKDIR/m87s2/runs/smoke/swaphist-ornith.json && go swaphist-old-v --arm old --arm-worktree $STACK_WORKDIR/m87s2/arms/old --model $V --schedule $STACK_WORKDIR/m87s2/runs/smoke/swaphist-v.json
echo "ALLDONE rc=$?"
