#!/bin/zsh
# M87 stage 2: the fork gate on the final fork commit, under the policy of stack branch fix/s45-scan-exceptions, after the unchanged-answers check
W=$STACK_WORKDIR/m87s2
cd $W/scanfix; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $W/runs/forkgate.status; }
while ! grep -q DEPDONE $W/runs/stackdep.status; do sleep 10; done
[ -f $W/runs/HOLD ] && { st "HOLD ALLGATES"; exit 2; }
st "START fork c978de9a policy $(git rev-parse --short HEAD)"
env PYTHONPATH=benchmark $STACK_REPO/.venv-bench/bin/python -m bench.local_gate run --repo mlx-vlm --sha c978de9ab3e6b90f9d324b38b400081c87da1038 --mlx-serve-sha 370edb48b019f15529e14b22bb1352871c9d949d > $W/runs/gate-fork.log 2>&1; st "END fork rc=$?"
st ALLGATES
