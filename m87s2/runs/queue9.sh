#!/bin/zsh
# after queue8: the four-chat capacity run at apc_max_hot 2, then 1, on slices A to C at c31c0e408f8b8c2a7b1be101d81c2865db1465fe
W=$STACK_WORKDIR/m87s2; cd $W
until grep -q ALLDONE runs/queue8.log; do sleep 10; done
git -C tool checkout -q --detach 96ae396d1 || { echo "ALLDONE tool"; exit 1 }
git -C arms/apc/src/mlx-vlm fetch -q $W/impl m87/stage2 && git -C arms/apc/src/mlx-vlm checkout -q --detach c31c0e408f8b8c2a7b1be101d81c2865db1465fe && git -C arms/apc add src/mlx-vlm && git -C arms/apc commit -q -m "trial arm: M87 stage 2 slices A to C, serial APC on both main models (never merged)

Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>" || { echo "ALLDONE arm"; exit 1 }
P=$(git -C arms/apc/src/mlx-vlm rev-parse HEAD); S=$(git -C arms/apc/src/mlx-serve rev-parse HEAD); mkdir -p runs/c1
for h in 2 1; do n=c1/hot$h
  python3 run-arm.py $n $W/tool capacity --capacity $W/runs/cap1/capacity.json --arm-worktree $W/arms/apc --vlm-pin $P --serve-pin $S --apc-max-hot $h --apc-memory-limit-gb 45 --out $W/runs/$n.json
  until grep -q END runs/$n.status 2>/dev/null; do sleep 5; done; echo "$n $(tail -1 runs/$n.status)"
done
echo ALLDONE
