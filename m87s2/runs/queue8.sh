#!/bin/zsh
# Part S (identity of every restore) on slices A and B at 867bde7f: per model, witnessed and unwitnessed, two windows then one
W=$STACK_WORKDIR/m87s2; cd $W
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
P=$(git -C arms/apc/src/mlx-vlm rev-parse HEAD); S=$(git -C arms/apc/src/mlx-serve rev-parse HEAD)
run() { n=$1; h=$2; shift 2; python3 run-arm.py $n $W/tool run --arm apc "$@" --arm-worktree $W/arms/apc --vlm-pin $P --serve-pin $S --apc-max-hot $h --apc-memory-limit-gb 45 --out $W/runs/$n.json; until grep -q END runs/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 runs/$n.status)"; }
for m in "ornith $O" "v $V"; do set -- ${=m}; k=$1; M=$2
  for h in 2 1; do
    run s1/w$h-$k $h --model $M --schedule $W/runs/p2/$k.json --witness
    run s1/a$h-$k $h --model $M --schedule $W/runs/p2/$k.json
  done
done
echo ALLDONE
