#!/bin/zsh
# final build ece0a94f: Part S and Part P (both models, two and one hot slots, the cold control), then the four chats
W=$STACK_WORKDIR/m87s2; cd $W
H2=9bc6efbb07a64c386d460f78ad004c115526a1cd; H1=3ef1726caff219fbea9539d6a47f0ce701205ad1
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
arm() { git -C arms/apc checkout -q --detach $1 && git -C arms/apc/src/mlx-vlm checkout -q --detach ece0a94f && P=$(git -C arms/apc/src/mlx-vlm rev-parse HEAD) && S=$(git -C arms/apc/src/mlx-serve rev-parse HEAD) && [[ -z "$(git -C arms/apc status --porcelain)" ]] }
run() { n=$1; h=$2; shift 2; python3 run-arm.py $n $W/tool "$@" --arm-worktree $W/arms/apc --vlm-pin $P --serve-pin $S --apc-max-hot $h --apc-memory-limit-gb 45 --out $W/runs/$n.json; until grep -q END runs/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 runs/$n.status)"; }
for h in 2 1; do
  [[ $h = 2 ]] && A=$H2 || A=$H1
  arm $A || { echo "ALLDONE arm"; exit 1 }
  for m in "ornith $O" "v $V"; do set -- ${=m}; k=$1; M=$2
    run f1/w$h-$k $h run --arm apc --model $M --schedule $W/runs/p2/$k.json --witness
    run f1/a$h-$k $h run --arm apc --model $M --schedule $W/runs/p2/$k.json
    [[ $h = 2 ]] && run f1/cold-$k $h run --arm apc-cold --model $M --schedule $W/runs/p2/$k.json
  done
done
echo IDENTITYDONE
for h in 2 1; do
  [[ $h = 2 ]] && A=$H2 || A=$H1
  arm $A || { echo "ALLDONE arm"; exit 1 }
  run f1/cap$h $h capacity --capacity $W/runs/cap1/capacity.json
done
echo ALLDONE
