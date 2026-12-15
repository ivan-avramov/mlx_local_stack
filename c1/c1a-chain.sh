#!/bin/zsh
# C1a GPU leg (candidate-1 instrument, frozen designer copy): V_T main, X main, V_T repeat. Exit code = first failing step.
set -u
D=$STACK_WORKDIR/fe-c1/designer/stack
cd $D
export PYTHONPATH=$STACK_WORKDIR/c1/vlm-w4
for step in "vt main" "x main" "vt repeat"; do
  arm=${step% *}; role=${step#* }
  .venv-bench/bin/python benchmark/spikes/m86_w4_c1_identity.py run --arm $arm --role $role --ids $STACK_WORKDIR/c1/ids.json --proof $STACK_WORKDIR/c1/proof.json --out $STACK_WORKDIR/c1/c1a-$arm-$role.json >> $STACK_WORKDIR/c1/c1a.log 2>&1
  rc=$?
  echo "STEP $arm $role rc=$rc $(date -u +%FT%TZ)" >> $STACK_WORKDIR/c1/c1a.log
  [[ $rc -ne 0 ]] && exit $rc
done
exit 0
