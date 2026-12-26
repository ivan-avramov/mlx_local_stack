#!/bin/zsh
# trial: slice A candidate 1 on the parity schedule, both models
cd $STACK_WORKDIR/m87s2
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
go() { n=$1; shift; python3 run-arm.py smoke/$n $STACK_WORKDIR/m87s2/instr-check run --arm apc --arm-worktree $STACK_WORKDIR/m87s2/arms/apc --vlm-pin 9972ff2b --serve-pin 370edb4 --apc-max-hot 2 --apc-memory-limit-gb 45 "$@" --out $STACK_WORKDIR/m87s2/runs/smoke/$n.json; until grep -q END $STACK_WORKDIR/m87s2/runs/smoke/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status)"; tail -1 $STACK_WORKDIR/m87s2/runs/smoke/$n.status | grep -q 'rc=0' }
go apcA-ornith --model $O --schedule $STACK_WORKDIR/m87s2/runs/smoke/ornith.json && echo ORNITHDONE && go apcA-v --model $V --schedule $STACK_WORKDIR/m87s2/runs/smoke/v.json
echo "ALLDONE rc=$?"
