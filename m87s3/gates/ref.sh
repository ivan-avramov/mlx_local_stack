#!/bin/zsh
# weekly serial reference on the candidate that passed both gates
W=$HOME/ws/mlx_local_stack_workdir/m87s3; G=$W/gates; L=$W/gatehouse/mlx_local_stack; B=19d571e04866a7b5dd889d1053478676e97d7e1e
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a; export PATH="$HOME/.orbstack/bin:$PATH"; PY=$L/.venv-bench/bin/python
st() { echo "$(date -u +%FT%TZ) $*" >> $G/ref-status; }
docker info >/dev/null 2>&1 || orbctl start >> $G/orb.log 2>&1; for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done; docker info >/dev/null 2>&1 || { st "STOP docker did not come up"; st DONE; exit 3; }
cd $L; st "REF START $B"; PYTHONPATH=benchmark $PY -m bench.local_gate reference --sha $B > $G/reference7.log 2>&1; rc=$?; st "REF END rc=$rc"; orbctl stop >> $G/orb.log 2>&1; st DONE
