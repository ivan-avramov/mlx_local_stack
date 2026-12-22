#!/bin/zsh
# L44: --limit 5 smoke of the I2 serve path on old and new2 before the chain's relaunch. Stops at the first nonzero.
set -u; R=${0:A:h}; S=$STACK_REPO; cd $S
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
for arm in old new2; do
  if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then st "REFUSE smoke-$arm :8000 busy"; exit 2; fi
  st "START smoke-$arm"
  .venv-bench/bin/python benchmark/bench/m87_s1_served.py run --arm $arm --arm-worktree $R/arms/$arm --proof $R/proof.json --schedule $R/i2-schedule.json --limit 5 --out $R/smoke-$arm.json > $R/smoke-$arm.log 2>&1; rc=$?
  st "END smoke-$arm rc=$rc"; [ $rc = 0 ] || exit $rc
done
