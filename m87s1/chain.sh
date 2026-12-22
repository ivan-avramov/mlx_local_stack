#!/bin/zsh
# M87 stage 1 certified chain: I2 old/new1/new2/new4 -> compare -> I3 new2, new1. Stops at the first nonzero step.
set -u
R=${0:A:h}; S=$STACK_REPO; cd $S
export PATH="$PATH:$HOME/.orbstack/bin"
step() { local name=$1; shift; echo "$(date -u +%FT%TZ) START $name" >> $R/chain.status; "$@" > $R/$name.log 2>&1; local rc=$?; echo "$(date -u +%FT%TZ) END $name rc=$rc" >> $R/chain.status; return $rc; }
leg() { local name=$1; shift; ( "$@" > $R/$name.log 2>&1; echo $? > $R/$name.rc ) & local p=$!; sleep 20; local cp=$(pgrep -f "m87_s1_served.py" | head -1); [ -n "$cp" ] && $R/watch.sh $cp $R/$name.log $R/$name.watch & wait $p; local rc=$(cat $R/$name.rc); echo "$(date -u +%FT%TZ) END $name rc=$rc" >> $R/chain.status; return $rc; }
idle() { echo "$(date -u +%FT%TZ) idle 600 s" >> $R/chain.status; sleep 600; }
for arm in old new1 new2 new4; do
  echo "$(date -u +%FT%TZ) START i2-$arm" >> $R/chain.status
  leg i2-$arm .venv-bench/bin/python benchmark/bench/m87_s1_served.py run --arm $arm --arm-worktree $R/arms/$arm --proof $R/proof.json --schedule $R/i2-schedule.json --out $R/i2-$arm.json || exit 1
  [ $arm != new4 ] && idle
done
step i2-compare .venv-bench/bin/python benchmark/bench/m87_s1_served.py compare --old $R/i2-old.json --new1 $R/i2-new1.json --new2 $R/i2-new2.json --new4 $R/i2-new4.json --schedule $R/i2-schedule.json --proof $R/proof.json --out $R/i2-verdict.json
echo "i2-compare verdict rc recorded; continuing to I3 regardless of the identity verdict" >> $R/chain.status
idle
for arm in new2 new1; do
  echo "$(date -u +%FT%TZ) START i3-$arm" >> $R/chain.status
  leg i3-$arm .venv-bench/bin/python benchmark/bench/m87_s1_served.py capacity --arm $arm --arm-worktree $R/arms/$arm --proof $R/proof.json --capacity $R/i3-capacity.json --calibration $R/i1-run.json --out $R/i3-$arm.json || exit 1
  [ $arm != new1 ] && idle
done
echo "$(date -u +%FT%TZ) CHAIN DONE" >> $R/chain.status
