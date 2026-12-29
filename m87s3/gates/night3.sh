#!/bin/zsh
# M87 stage 3, third round: the stack gate again, launched from a clone that has its own main
W=$HOME/ws/mlx_local_stack_workdir/m87s3; G=$W/gates; L=$W/gatehouse/mlx_local_stack
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a; export PATH="$HOME/.orbstack/bin:$PATH"; PY=$L/.venv-bench/bin/python; B=$(git -C $L rev-parse main)
st() { echo "$(date -u +%FT%TZ) $*" >> $G/status; }
cd $L; st "STACK START $B"; PYTHONPATH=benchmark $PY -m bench.local_gate run --repo stack --sha $B > $G/gate-stack7.log 2>&1; rc=$?; st "STACK END rc=$rc"; orbctl stop >> $G/orb.log 2>&1; st DONE
