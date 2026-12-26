#!/bin/zsh
# slice A candidate 2: parity arms on both models, compare, then the four-chat capacity trial
W=$STACK_WORKDIR/m87s2; cd $W
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
P=$(git -C arms/apc/src/mlx-vlm rev-parse HEAD); S=$(git -C arms/apc/src/mlx-serve rev-parse HEAD)
go() { n=$1; shift; python3 run-arm.py $n $W/tool "$@" --arm-worktree $W/arms/apc --vlm-pin $P --serve-pin $S --apc-max-hot 2 --apc-memory-limit-gb 45 --out $W/runs/$n.json; until grep -q END runs/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 runs/$n.status)"; tail -1 runs/$n.status | grep -q 'rc=0' }
go a2/apc-ornith run --arm apc --model $O --schedule $W/runs/p1/ornith.json && go a2/apc-v run --arm apc --model $V --schedule $W/runs/p1/v.json && echo PARITYDONE && go a2/cold-ornith run --arm apc-cold --model $O --schedule $W/runs/p1/ornith.json && go a2/cold-v run --arm apc-cold --model $V --schedule $W/runs/p1/v.json && echo COLDDONE
echo "arms rc=$?"
go a2/hot2 capacity --capacity $W/runs/cap0/capacity.json
echo "ALLDONE rc=$?"
