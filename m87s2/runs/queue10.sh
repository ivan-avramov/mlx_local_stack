#!/bin/zsh
# slices A to C at e9684c3d: Part S with one hot slot (both models), then the four chats with one and with two hot slots
W=$STACK_WORKDIR/m87s2; cd $W
H2=5384de7adb464fc30fc62c0d3d45b2a09efa8821; H1=8d3716109cc9d13ad8ad63823893854a7b428015
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
arm() { git -C arms/apc checkout -q --detach $1 && P=$(git -C arms/apc/src/mlx-vlm rev-parse HEAD) && S=$(git -C arms/apc/src/mlx-serve rev-parse HEAD) }
run() { n=$1; h=$2; shift 2; python3 run-arm.py $n $W/tool "$@" --arm-worktree $W/arms/apc --vlm-pin $P --serve-pin $S --apc-max-hot $h --apc-memory-limit-gb 45 --out $W/runs/$n.json; until grep -q END runs/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 runs/$n.status)"; }
arm $H1 || { echo "ALLDONE arm"; exit 1 }
for m in "ornith $O" "v $V"; do set -- ${=m}; k=$1; M=$2
  run s2/w1-$k 1 run --arm apc --model $M --schedule $W/runs/p2/$k.json --witness
  run s2/a1-$k 1 run --arm apc --model $M --schedule $W/runs/p2/$k.json
done
echo IDENTITYDONE
run c2/hot1 1 capacity --capacity $W/runs/cap1/capacity.json
arm $H2 || { echo "ALLDONE arm"; exit 1 }
run c2/hot2 2 capacity --capacity $W/runs/cap1/capacity.json
echo ALLDONE
