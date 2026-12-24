#!/bin/zsh
# C484: full stack gate on the bump candidate (branch chore/s44-stack-bump), after the reversed memory and speed pair
cd $STACK_REPO; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $STACK_WORKDIR/sync-s44/stackgate.status; }
while ! grep -qE "CAP DONE|STOP|REFUSE|ABORT" $STACK_WORKDIR/sync-s44/cap2/status 2>/dev/null; do sleep 15; done
[ -f $STACK_WORKDIR/sync-s44/HOLD ] && { st "HOLD GATEDONE"; exit 2; }
sleep 30; st "START stack f0aea7ff9552f310ebbb7eb0a5b26313b9ad12ca"; env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo stack --sha f0aea7ff9552f310ebbb7eb0a5b26313b9ad12ca > $STACK_WORKDIR/sync-s44/gate-stack.log 2>&1; st "END stack rc=$?"; st GATEDONE
