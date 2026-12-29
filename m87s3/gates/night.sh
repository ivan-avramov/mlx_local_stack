#!/bin/zsh
# M87 stage 3, night of 28 Dec: heat test in High Power mode, stack gate after midnight, weekly serial reference of the same commit
W=$HOME/ws/mlx_local_stack_workdir/m87s3; G=$W/gates; L=$W/land; P=$W/P29; A=$W/arms/b2ship; F=edd858cf6bc50a9ea839c769b6e920b4ba62778d
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a; export PATH="$HOME/.orbstack/bin:$PATH"
st() { echo "$(date -u +%FT%TZ) $*" >> $G/status; }
stop() { st "STOP: $*"; st NIGHTDONE; exit 3; }
sleep 900; pmset -g ac > $P/power-high.txt; st "HEAT START"; cd $HOME/ws/mlx_local_stack
./scripts/clean_agent_env.sh env PYTHONPATH=benchmark .venv-bench/bin/python $P/heat.py $A $P/heat-high.json $(git -C $A/src/mlx-vlm rev-parse HEAD) $(git -C $A/src/mlx-serve rev-parse HEAD) high > $P/heat-high.log 2>&1 < /dev/null; st "HEAT END rc=$?"
until [ "$(date +%Y%m%d%H%M)" -ge 202612290003 ]; do sleep 20; done
[ -f $G/HOLD ] && stop HOLD
lsof -t -nP -iTCP:8000 -sTCP:LISTEN >/dev/null && stop "port 8000 is still taken"
B=$(git -C $L rev-parse HEAD); [ "$(git -C $L ls-tree $B src/mlx-vlm | awk '{print $3}')" = $F ] || stop "the bump names another fork commit"
mine=0; docker info >/dev/null 2>&1 || { mine=1; orbctl start >> $G/orb.log 2>&1; }; for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done; docker info >/dev/null 2>&1 || stop "docker did not come up"; sleep 30
st "STACK START $B"; PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo stack --sha $B > $G/gate-stack5.log 2>&1; rc=$?; st "STACK END rc=$rc"
if [ $rc = 0 ] && [ ! -f $G/HOLD ]; then st "REFERENCE START $B"; PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate reference --sha $B > $G/reference5.log 2>&1; st "REFERENCE END rc=$?"; fi
[ $mine = 1 ] && { orbctl stop >> $G/orb.log 2>&1; st "OrbStack stopped again"; }
st NIGHTDONE
