#!/bin/zsh
# M87 stage 2: full stack gate on the bump commit after a PASS of the fork gate; starts OrbStack and stops it again if it was off
cd $STACK_REPO; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
export PATH="$HOME/.orbstack/bin:$PATH"
st() { echo "$(date -u +%FT%TZ) $*" >> $STACK_WORKDIR/m87s2/runs/stackgate.status; }
while ! grep -q ALLGATES $STACK_WORKDIR/m87s2/runs/forkgate.status 2>/dev/null; do sleep 15; done
grep -q "END fork rc=0" $STACK_WORKDIR/m87s2/runs/forkgate.status || { st "SKIP: the fork gate did not pass GATEDONE"; exit 3; }
grep -q " rc=[1-9]" $STACK_WORKDIR/m87s2/runs/stackdep.status && { st "SKIP: a fork-dependent stack test failed GATEDONE"; exit 3; }
[ -f $STACK_WORKDIR/m87s2/runs/HOLD ] && { st "HOLD GATEDONE"; exit 2; }
mine=0; docker info >/dev/null 2>&1 || { mine=1; st "starting OrbStack"; orbctl start >> $STACK_WORKDIR/m87s2/runs/orb.log 2>&1; }
for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done
docker info >/dev/null 2>&1 || { st "REFUSE: docker did not come up GATEDONE"; exit 2; }
st "docker up; containers: $(docker ps -q | wc -l | tr -d ' ')"; sleep 30
st "START stack 5f64b59aa277023d4666a52a14a0a37809b67ed9"; env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo stack --sha 5f64b59aa277023d4666a52a14a0a37809b67ed9 > $STACK_WORKDIR/m87s2/runs/gate-stack.log 2>&1; rc=$?; st "END stack rc=$rc"
[ $mine = 1 ] && { orbctl stop >> $STACK_WORKDIR/m87s2/runs/orb.log 2>&1; st "OrbStack stopped again"; }
st GATEDONE; exit $rc
