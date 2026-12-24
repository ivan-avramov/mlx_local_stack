#!/bin/zsh
# repeat of the mlx-vlm gate on the corrected skip baseline, after the identity chain ends for any reason
cd $STACK_REPO; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $STACK_WORKDIR/sync-s44/vlmgate2.status; }
while ! grep -qE "CERT3 DONE|STOP|REFUSE" $STACK_WORKDIR/r1id/cert3/status 2>/dev/null; do sleep 15; done
[ -f $STACK_WORKDIR/sync-s44/HOLD ] && { st "HOLD DONE"; exit 2; }
st "START mlx-vlm b96f5430"; env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo mlx-vlm --sha b96f5430fc84e7b47a8d87dc5cfabe403383f9d3 --mlx-serve-sha 3fb53230f575421f243ecb18e696529ca30044ac > $STACK_WORKDIR/sync-s44/gate-vlm2.log 2>&1; rc=$?; st "END mlx-vlm rc=$rc"; st DONE; exit $rc
