#!/bin/zsh
# C484: full stack gate on the bump candidate, after the repeated-decode check; starts OrbStack for the gate and stops it again if it was off
cd $STACK_REPO; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
export PATH="$HOME/.orbstack/bin:$PATH"
st() { echo "$(date -u +%FT%TZ) $*" >> $STACK_WORKDIR/sync-s44/stackgate2.status; }
while ! grep -qE "CAP DONE|STOP|REFUSE|ABORT" $STACK_WORKDIR/sync-s44/cap3/status 2>/dev/null; do sleep 15; done
[ -f $STACK_WORKDIR/sync-s44/HOLD ] && { st "HOLD GATEDONE"; exit 2; }
mine=0; docker info >/dev/null 2>&1 || { mine=1; st "starting OrbStack"; orbctl start >> $STACK_WORKDIR/sync-s44/orb.log 2>&1; }
for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done
docker info >/dev/null 2>&1 || { st "REFUSE: docker did not come up GATEDONE"; exit 2; }
st "docker up; containers: $(docker ps -q | wc -l | tr -d ' ')"; sleep 30
st "START stack f0aea7ff9552f310ebbb7eb0a5b26313b9ad12ca"; env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo stack --sha f0aea7ff9552f310ebbb7eb0a5b26313b9ad12ca > $STACK_WORKDIR/sync-s44/gate-stack2.log 2>&1; rc=$?; st "END stack rc=$rc"
[ $mine = 1 ] && { orbctl stop >> $STACK_WORKDIR/sync-s44/orb.log 2>&1; st "OrbStack stopped again"; }
st GATEDONE; exit $rc
