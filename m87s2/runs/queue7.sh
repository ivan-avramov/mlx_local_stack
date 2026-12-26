#!/bin/zsh
# slice B candidate 1: parity on both models; the reference arms on the re-frozen schedule; then the four-chat capacity trial
W=$STACK_WORKDIR/m87s2; cd $W
O=Ornith-1.0-35B-mlx-uniform-4bit; V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
P=$(git -C arms/apc/src/mlx-vlm rev-parse HEAD); S=$(git -C arms/apc/src/mlx-serve rev-parse HEAD)
run() { n=$1; shift; python3 run-arm.py $n $W/tool "$@" --out $W/runs/$n.json; until grep -q END runs/$n.status 2>/dev/null; do sleep 2; done; echo "$n $(tail -1 runs/$n.status)"; tail -1 runs/$n.status | grep -q 'rc=0' }
apc() { n=$1; shift; run $n "$@" --arm-worktree $W/arms/apc --vlm-pin $P --serve-pin $S --apc-max-hot 2 --apc-memory-limit-gb 45 }
apc b1/apc-ornith run --arm apc --model $O --schedule $W/runs/p2/ornith.json
apc b1/apc-v run --arm apc --model $V --schedule $W/runs/p2/v.json
echo APCDONE
for m in "ornith $O" "v $V"; do set -- ${=m}
  run p2/old-$1 run --arm old --arm-worktree $W/arms/old --model $2 --schedule $W/runs/p2/$1.json --cases image_swap
  run p2/legacy-$1 run --arm legacy --arm-worktree $W/arms/legacy --model $2 --schedule $W/runs/p2/$1.json
done
echo REFDONE
apc b1/hot2 capacity --capacity $W/runs/cap0/capacity.json
echo "ALLDONE rc=$?"
