#!/bin/zsh
# after queue11: criterion 4, the transient bounds on the final build (both layouts, three lengths)
W=$STACK_WORKDIR/m87s2; S=$STACK_REPO; cd $W
until grep -q ALLDONE runs/queue11.log; do sleep 15; done
sleep 20
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { echo "ALLDONE REFUSED port $p in use"; exit 2; }; done
V=$(git -C arms/apc/src/mlx-vlm rev-parse HEAD)
echo "$(date -u +%FT%TZ) START transient $V"
PYTHONPATH=$W/arms/apc/src/mlx-vlm $S/.venv-bench/bin/python $S/benchmark/spikes/m87_s2_transient.py run --fixtures $S/benchmark/results/m87/s1/i1-s41/i1-fixtures.json --fork-sha $V --out $W/runs/f1/transient.json > runs/f1/transient.log 2>&1
echo "$(date -u +%FT%TZ) END transient rc=$?"
echo ALLDONE
