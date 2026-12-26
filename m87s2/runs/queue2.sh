#!/bin/zsh
# trial: swapped picture with thinking off on the old arm (both models), then the whole legacy arm on V
cd $STACK_WORKDIR/m87s2
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
go() { n=$1; shift; python3 run-arm.py smoke/$n $STACK_WORKDIR/m87s2/instr-check run "$@" --out $STACK_WORKDIR/m87s2/runs/smoke/$n.json; until grep -q END $STACK_WORKDIR/m87s2/runs/smoke/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status)"; tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status | grep -q 'rc=0' }
go swapoff-old-ornith --arm old --arm-worktree $STACK_WORKDIR/m87s2/arms/old --model $O --schedule $STACK_WORKDIR/m87s2/runs/smoke/swapoff-ornith.json && go swapoff-old-v --arm old --arm-worktree $STACK_WORKDIR/m87s2/arms/old --model $V --schedule $STACK_WORKDIR/m87s2/runs/smoke/swapoff-v.json && echo SWAPDONE && go legacy-v --arm legacy --arm-worktree $STACK_WORKDIR/m87s2/arms/legacy --model $V --schedule $STACK_WORKDIR/m87s2/runs/smoke/v.json
echo "ALLDONE rc=$?"
