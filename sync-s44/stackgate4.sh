#!/bin/zsh
# C484: full stack gate on the bump candidate, after the repeated-decode check; starts OrbStack for the gate and stops it again if it was off
cd $STACK_REPO; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
export PATH="$HOME/.orbstack/bin:$PATH"
st() { echo "$(date -u +%FT%TZ) $*" >> $STACK_WORKDIR/sync-s44/stackgate4.status; }
[ -f $STACK_WORKDIR/sync-s44/HOLD ] && { st "HOLD GATEDONE"; exit 2; }
mine=0; docker info >/dev/null 2>&1 || { mine=1; st "starting OrbStack"; orbctl start >> $STACK_WORKDIR/sync-s44/orb.log 2>&1; }
for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done
docker info >/dev/null 2>&1 || { st "REFUSE: docker did not come up GATEDONE"; exit 2; }
st "docker up; containers: $(docker ps -q | wc -l | tr -d ' ')"; sleep 30
st "START stack 9928bd3b35965efdd93b5f5ac19570c79c9d9131"; env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo stack --sha 9928bd3b35965efdd93b5f5ac19570c79c9d9131 > $STACK_WORKDIR/sync-s44/gate-stack4.log 2>&1; rc=$?; st "END stack rc=$rc"
[ $mine = 1 ] && { orbctl stop >> $STACK_WORKDIR/sync-s44/orb.log 2>&1; st "OrbStack stopped again"; }
st GATEDONE; exit $rc
