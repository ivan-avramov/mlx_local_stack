#!/bin/zsh
# After the small checks: one request alone on /v1/completions, APC off, released library, then the candidate
set -u
W=$HOME/ws/mlx_local_stack_workdir/m87s3; K=$W/A4; cd $HOME/ws/mlx_local_stack
st() { echo "$(date -u +%FT%TZ) $*" >> $K/cmpl.status; }
until grep -q S8DONE $W/SW/status; do sleep 10; done; sleep 20
for p in 8000 8091 8092; do lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && { st "port $p in use"; st CMPLDONE; exit 2; }; done
for x in today=$K/arms/today cand=$W/arms/b2ship; do n=${x%%=*}; A=${x#*=}; V=$(git -C $A/src/mlx-vlm rev-parse HEAD); S=$(git -C $A/src/mlx-serve rev-parse HEAD)
 for m in Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit Ornith-1.0-35B-mlx-uniform-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit; do
  ./scripts/clean_agent_env.sh .venv-bench/bin/python $K/cmpl.py run $m $A $V $S $K/cmpl-$n-$m.json > $K/cmpl-$n-$m.log 2>&1 < /dev/null; r=$?; st "$n $m rc=$r"; sleep 15
 done; done
.venv-bench/bin/python $K/cmpl.py compare $K > $K/cmpl-compare.out 2>&1; r=$?; st "compare rc=$r"; st CMPLDONE
