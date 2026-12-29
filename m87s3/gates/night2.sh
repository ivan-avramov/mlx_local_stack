#!/bin/zsh
# M87 stage 3, second round (C512): both gates on the candidate, from the checkout that holds the exception
W=$HOME/ws/mlx_local_stack_workdir/m87s3; G=$W/gates; L=$W/land; F=edd858cf6bc50a9ea839c769b6e920b4ba62778d; SV=370edb48b019f15529e14b22bb1352871c9d949d
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a; export PATH="$HOME/.orbstack/bin:$PATH"; PY=$L/.venv-bench/bin/python; B=$(git -C $L rev-parse HEAD)
st() { echo "$(date -u +%FT%TZ) $*" >> $G/status; }
stop() { st "STOP: $*"; st NIGHTDONE; exit 3; }
sleep 45; cd $L; st "FORK START $F"; PYTHONPATH=benchmark $PY -m bench.local_gate run --repo mlx-vlm --sha $F --mlx-serve-sha $SV > $G/gate-fork6.log 2>&1; rc=$?; st "FORK END rc=$rc"; [ $rc = 0 ] || stop "fork gate"
[ -f $G/HOLD ] && stop HOLD
docker info >/dev/null 2>&1 || orbctl start >> $G/orb.log 2>&1; for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done; docker info >/dev/null 2>&1 || stop "docker did not come up"; sleep 30
st "STACK START $B"; PYTHONPATH=benchmark $PY -m bench.local_gate run --repo stack --sha $B > $G/gate-stack6.log 2>&1; rc=$?; st "STACK END rc=$rc"; orbctl stop >> $G/orb.log 2>&1; st NIGHTDONE
