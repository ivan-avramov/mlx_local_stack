#!/bin/zsh
# L27 preview: I3 capacity on new2 at mlx-vlm 274a5fe0 with the v0.2.4 instrument (descriptive, not certified).
# Gate: the fix-7b implementer (pid given) has exited, no pytest running, :8000 free, 140 W AC, battery >= 80 %.
set -u
R=${0:A:h}; S=$STACK_REPO; O=$STACK_WORKDIR/m87s1; cd $S
export PATH="$PATH:$HOME/.orbstack/bin"
wait_pid=$1
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
st "WAIT for pid $wait_pid"
while kill -0 $wait_pid 2>/dev/null; do sleep 30; done
while pgrep -f "pytest" >/dev/null; do st "pytest running; waiting"; sleep 60; done
if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then st "REFUSE :8000 busy"; exit 2; fi
w=$(pmset -g ac | awk '/Wattage/{print $3}'); b=$(pmset -g batt | grep -o '[0-9]*%' | tr -d %)
if [ "$w" != "140W" ] || [ "${b:-0}" -lt 80 ]; then st "REFUSE power wattage=$w battery=$b"; exit 2; fi
st "START i3p-new2 (wattage=$w battery=$b)"
( .venv-bench/bin/python benchmark/bench/m87_s1_served.py capacity --arm new2 --arm-worktree $R/arms/new2 --proof $R/proof.json --capacity $O/i3-capacity.json --calibration $O/i1-run.json --out $R/i3p-new2.json > $R/i3p-new2.log 2>&1; echo $? > $R/i3p-new2.rc ) &
p=$!; sleep 20; cp=$(pgrep -f "m87_s1_served.py capacity" | head -1); [ -n "$cp" ] && $R/watch.sh $cp $R/i3p-new2.log $R/i3p-new2.watch &
wait $p; rc=$(cat $R/i3p-new2.rc); st "END i3p-new2 rc=$rc"
exit $rc
