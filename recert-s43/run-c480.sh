#!/bin/zsh
# L65: the full criterion-2 run (every served model, every corpus), CPU only, from main.
S=~/ws/mlx_local_stack; W=${0:A:h}; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
echo "$(date -u +%FT%TZ) RECERT-C480 start (stack $(git rev-parse --short HEAD))" >> $W/status
PYTHONPATH=benchmark .venv-bench/bin/python -m bench.stl_recert run --jobs 3 --out-dir benchmark/results/r1/recert/s43-c480 > $W/run-c480.log 2>&1
rc=$?; echo "$(date -u +%FT%TZ) RECERT-C480 END rc=$rc" >> $W/status
