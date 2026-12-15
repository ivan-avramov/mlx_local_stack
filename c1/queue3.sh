#!/bin/zsh
# After queue2: gate on the C1b smoke, then the C1b schedule, compare, C1c, C1d analyze. Exit = first failing step.
set -u
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
cd $STACK_REPO
L=$STACK_WORKDIR/c1/queue3.log
while ps -p 15131 > /dev/null 2>&1; do sleep 30; done
grep -q "STEP c1d-run rc=0" $STACK_WORKDIR/c1/queue2.log || { echo "STEP queue2 did not finish clean" >> $L; exit 8; }
.venv-bench/bin/python $STACK_WORKDIR/c1/smoke_gate.py $STACK_WORKDIR/c1/c1b-smoke/b1-vt.json >> $L 2>&1; rc=$?; echo "STEP smoke-gate rc=$rc $(date -u +%FT%TZ)" >> $L; [[ $rc -ne 0 ]] && exit 7
for u in "b1 vt" "b1 v" "b1 x" "b2 v" "b2 x" "b2 vt" "b3 x" "b3 vt" "b3 v" "r vt"; do
  unit=${u% *}; arm=${u#* }
  lsof -nP -iTCP:8000 -sTCP:LISTEN > /dev/null && { echo "STEP :8000 busy before $unit $arm" >> $L; exit 9; }
  .venv-bench/bin/python benchmark/bench/m86_w4_c1.py run --unit $unit --arm $arm --arm-worktree $STACK_WORKDIR/c1/arms/$arm --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --run-dir $STACK_WORKDIR/c1/c1b >> $L 2>&1
  rc=$?; echo "STEP c1b $unit $arm rc=$rc $(date -u +%FT%TZ)" >> $L; [[ $rc -ne 0 ]] && exit $rc
done
.venv-bench/bin/python benchmark/bench/m86_w4_c1.py compare --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --run-dir $STACK_WORKDIR/c1/c1b --out $STACK_WORKDIR/c1/c1b.json >> $L 2>&1
echo "STEP c1b-compare rc=$? $(date -u +%FT%TZ)" >> $L
lsof -nP -iTCP:8000 -sTCP:LISTEN > /dev/null && { echo "STEP :8000 busy before c1c" >> $L; exit 9; }
.venv-bench/bin/python benchmark/bench/m86_w4_c1.py c1c --arm-worktree $STACK_WORKDIR/c1/arms/vt --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --c1b-run-dir $STACK_WORKDIR/c1/c1b --out $STACK_WORKDIR/c1/c1c.json >> $L 2>&1
echo "STEP c1c rc=$? $(date -u +%FT%TZ)" >> $L
.venv-bench/bin/python benchmark/spikes/m86_w4_c1_drift.py analyze --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --fixtures $STACK_WORKDIR/c1/c1d-fixtures.json --run $STACK_WORKDIR/c1/c1d-run.json --out $STACK_WORKDIR/c1/c1d.json >> $L 2>&1
echo "STEP c1d-analyze rc=$? $(date -u +%FT%TZ)" >> $L
exit 0
