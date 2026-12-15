#!/bin/zsh
# After the C1a chain: C1b smoke (b1 V_T, --limit 5), then C1d freeze + run. Exit = first failing step.
set -u
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
cd $STACK_REPO
while ps -p 95783 > /dev/null 2>&1; do sleep 30; done
lsof -nP -iTCP:8000 -sTCP:LISTEN && { echo "STEP :8000 busy"; exit 9; }
.venv-bench/bin/python benchmark/bench/m86_w4_c1.py run --unit b1 --arm vt --limit 5 --arm-worktree $STACK_WORKDIR/c1/arms/vt --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --run-dir $STACK_WORKDIR/c1/c1b-smoke >> $STACK_WORKDIR/c1/queue2.log 2>&1
rc=$?; echo "STEP c1b-smoke rc=$rc $(date -u +%FT%TZ)" >> $STACK_WORKDIR/c1/queue2.log; [[ $rc -ne 0 ]] && exit $rc
lsof -nP -iTCP:8000 -sTCP:LISTEN && { echo "STEP :8000 still busy after smoke" >> $STACK_WORKDIR/c1/queue2.log; exit 9; }
PYTHONPATH=$STACK_WORKDIR/c1/vlm-w4 .venv-bench/bin/python benchmark/spikes/m86_w4_c1_drift.py freeze --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --out $STACK_WORKDIR/c1/c1d-fixtures.json >> $STACK_WORKDIR/c1/queue2.log 2>&1
rc=$?; echo "STEP c1d-freeze rc=$rc $(date -u +%FT%TZ)" >> $STACK_WORKDIR/c1/queue2.log; [[ $rc -ne 0 ]] && exit $rc
PYTHONPATH=$STACK_WORKDIR/c1/vlm-w4 .venv-bench/bin/python benchmark/spikes/m86_w4_c1_drift.py run --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --fixtures $STACK_WORKDIR/c1/c1d-fixtures.json --out $STACK_WORKDIR/c1/c1d-run.json >> $STACK_WORKDIR/c1/queue2.log 2>&1
rc=$?; echo "STEP c1d-run rc=$rc $(date -u +%FT%TZ)" >> $STACK_WORKDIR/c1/queue2.log; exit $rc
