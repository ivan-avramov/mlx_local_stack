#!/bin/zsh
# M87 stage 2: the stack tests that read the fork, against the new fork commit, before the full gate
W=$STACK_WORKDIR/m87s2; cd $W/scanfix/benchmark
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
export PYTHONPATH=$W/scanfix/benchmark:$W/scanfix/src/mlx-vlm
PY=$W/scanfix/.venv-bench/bin/python; rm=/bin/rm; $rm -f $W/runs/stackdep.status
run() { local n=$1; shift; $PY -m pytest -q -rs -p no:cacheprovider "$@" > $W/runs/stackdep-$n.log 2>&1; local rc=$?; echo "$(date -u +%FT%TZ) $n rc=$rc" >> $W/runs/stackdep.status; }
P=(${(f)"$(<$W/runs/dep.par)"}); S=(${(f)"$(<$W/runs/dep.ser)"})
$PY -c "import mlx_vlm;print(mlx_vlm.__file__)" > $W/runs/stackdep-where.log 2>&1
for k in 1 2 3 4 5 6; do a=(); for ((i=k;i<=$#P;i+=6)); do a+=$P[i]; done; run p$k $a & done; wait
run ser $S; echo DEPDONE >> $W/runs/stackdep.status
