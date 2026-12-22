#!/bin/zsh
# M87 stage 1 I3 capacity: new2 then new1, gated; 10 min idle between.
set -u
R=${0:A:h}; S=$STACK_REPO; cd $S
export PATH="$PATH:$HOME/.orbstack/bin"
leg() { local name=$1; shift; ( "$@" > $R/$name.log 2>&1; echo $? > $R/$name.rc ) & local p=$!; sleep 20; local cp=$(pgrep -f "m87_s1_served.py" | head -1); [ -n "$cp" ] && $R/watch.sh $cp $R/$name.log $R/$name.watch & wait $p; local rc=$(cat $R/$name.rc); echo "$(date -u +%FT%TZ) END $name rc=$rc" >> $R/chain.status; return $rc; }
for arm in new2 new1; do
  echo "$(date -u +%FT%TZ) START i3b-$arm" >> $R/chain.status
  leg i3b-$arm .venv-bench/bin/python benchmark/bench/m87_s1_served.py capacity --arm $arm --arm-worktree $R/arms/$arm --proof $R/proof.json --capacity $R/i3-capacity.json --calibration $R/i1-run.json --out $R/i3b-$arm.json || exit 1
  [ $arm != new1 ] && { echo "$(date -u +%FT%TZ) idle 600 s" >> $R/chain.status; sleep 600; }
done
echo "$(date -u +%FT%TZ) I3 CHAIN DONE" >> $R/chain.status
