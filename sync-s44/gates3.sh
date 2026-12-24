#!/bin/zsh
# C484: both fork gates under the policy that holds the prepared exceptions (stack branch fix/s44-fork-scan), after the memory and speed check
cd $STACK_WORKDIR/sync-s44/scan; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $STACK_WORKDIR/sync-s44/gates3.status; }
PY=$STACK_REPO/.venv-bench/bin/python
while ! grep -qE "CAP DONE|STOP|REFUSE|ABORT" $STACK_WORKDIR/sync-s44/cap/status 2>/dev/null; do sleep 15; done
[ -f $STACK_WORKDIR/sync-s44/HOLD ] && { st "HOLD ALLDONE"; exit 2; }
st "START mlx-serve"; env PYTHONPATH=benchmark $PY -m bench.local_gate run --repo mlx-serve --sha 3fb53230f575421f243ecb18e696529ca30044ac > $STACK_WORKDIR/sync-s44/gate3-serve.log 2>&1; st "END mlx-serve rc=$?"
st "START mlx-vlm"; env PYTHONPATH=benchmark $PY -m bench.local_gate run --repo mlx-vlm --sha b96f5430fc84e7b47a8d87dc5cfabe403383f9d3 --mlx-serve-sha 3fb53230f575421f243ecb18e696529ca30044ac > $STACK_WORKDIR/sync-s44/gate3-vlm.log 2>&1; st "END mlx-vlm rc=$?"
st ALLDONE
