#!/bin/zsh
cd $STACK_REPO; set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $STACK_WORKDIR/sync-s44/forkgates.status; }
G=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run)
st "START mlx-serve 3fb53230"; $G --repo mlx-serve --sha 3fb53230f575421f243ecb18e696529ca30044ac > $STACK_WORKDIR/sync-s44/gate-serve.log 2>&1; rc=$?; st "END mlx-serve rc=$rc"; [ $rc = 0 ] || { st DONE; exit $rc; }
st "START mlx-vlm b96f5430"; $G --repo mlx-vlm --sha b96f5430fc84e7b47a8d87dc5cfabe403383f9d3 --mlx-serve-sha 3fb53230f575421f243ecb18e696529ca30044ac > $STACK_WORKDIR/sync-s44/gate-vlm.log 2>&1; rc=$?; st "END mlx-vlm rc=$rc"; st DONE; exit $rc
