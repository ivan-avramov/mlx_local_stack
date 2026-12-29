#!/bin/zsh
# M87 stage 3, fourth try after the test file rename: heat test, then fork gate, then stack gate; the prechecks passed on the same library code
W=$HOME/ws/mlx_local_stack_workdir/m87s3; G=$W/gates; L=$W/land; F=edd858cf6bc50a9ea839c769b6e920b4ba62778d; SV=370edb48b019f15529e14b22bb1352871c9d949d; B=$(git -C $L rev-parse HEAD)
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a; export PATH="$HOME/.orbstack/bin:$PATH"; PY=$L/.venv-bench/bin/python
st() { echo "$(date -u +%FT%TZ) $*" >> $G/status; }
stop() { st "STOP: $*"; st GATEDONE; exit 3; }
until grep -q HEATEND $W/P29/status 2>/dev/null; do sleep 15; done; sleep 45
[ "$(git -C $L ls-tree HEAD src/mlx-vlm | awk '{print $3}')" = $F ] || stop "the bump names another fork commit"
[ -f $G/HOLD ] && stop HOLD
cd $L; st "FORK START $F"; PYTHONPATH=benchmark $PY -m bench.local_gate run --repo mlx-vlm --sha $F --mlx-serve-sha $SV > $G/gate-fork4.log 2>&1; rc=$?; st "FORK END rc=$rc"; [ $rc = 0 ] || stop "fork gate"
[ -f $G/HOLD ] && stop HOLD
[ $(date +%H) -ge 21 ] && stop "too late: the stack gate would cross local midnight"
mine=0; docker info >/dev/null 2>&1 || { mine=1; orbctl start >> $G/orb.log 2>&1; }; for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done; docker info >/dev/null 2>&1 || stop "docker did not come up"; sleep 30
cd $HOME/ws/mlx_local_stack; st "STACK START $B"; PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo stack --sha $B > $G/gate-stack4.log 2>&1; rc=$?; st "STACK END rc=$rc"
[ $mine = 1 ] && { orbctl stop >> $G/orb.log 2>&1; st "OrbStack stopped again"; }
st GATEDONE; exit $rc
