#!/bin/zsh
# M87 stage 1 certified chain (L41): I1 -> I3 new2, new1 -> I2 old, new1, new2, new4 -> compare, on mlx-vlm 2d30bb42 with the
# v0.2.7 instruments (f0d3c804d). Gate before every leg: no pytest, no special-token implementer, :8000 free, 140 W, battery >= 80 %.
# Policy: VOID (5), ABORT (1), REFUSED (2) stop; FAULT (6) reruns that leg once; PASS / FAIL / INCONCLUSIVE continue.
set -u
R=${0:A:h}; S=$STACK_REPO; F=$STACK_WORKDIR/wt-mlx-vlm-m87s1; cd $S
export PATH="$PATH:$HOME/.orbstack/bin"
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
gate() {
  while pgrep -f "resume c615c1da" >/dev/null || pgrep -f pytest >/dev/null; do sleep 60; done
  if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then st "REFUSE $1: :8000 busy"; exit 2; fi
  local w=$(pmset -g ac | awk '/Wattage/{print $3}') b=$(pmset -g batt | grep -o '[0-9]*%' | tr -d %)
  if [ "$w" != "140W" ] || [ "${b:-0}" -lt 80 ]; then st "REFUSE $1: power wattage=$w battery=$b"; exit 2; fi
  st "START $1 (wattage=$w battery=$b)"
}
leg() {   # leg <name> <pattern-for-watch> <cmd...>; returns the command's rc
  local name=$1 pat=$2; shift 2
  ( "$@" > $R/$name.log 2>&1; echo $? > $R/$name.rc ) &
  local p=$!; sleep 30; local cp=$(pgrep -f "$pat" | head -1); [ -n "$cp" ] && $R/watch.sh $cp $R/$name.log $R/$name.watch &
  wait $p; local rc=$(cat $R/$name.rc); st "END $name rc=$rc"; return $rc
}
run_leg() {  # with the fault rerun
  local name=$1; shift
  gate $name; leg $name "$@"; local rc=$?
  if [ $rc = 6 ]; then st "FAULT $name: rerun once"; /bin/mv $R/$name.log $R/$name.fault1.log; gate $name; leg $name "$@"; rc=$?; fi
  case $rc in 0|3|4) return 0;; *) st "STOP after $name rc=$rc"; exit $rc;; esac
}
idle() { st "idle 600 s"; sleep 600; }
st "CHAIN START"
gate i1; leg i1-run "m87_s1_transient.py run" env PYTHONPATH=$F .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py run --proof $R/proof.json --fixtures $R/i1-fixtures.json --out $R/i1-run.json || { st "STOP i1 run rc=$?"; exit 1; }
PYTHONPATH=$F .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py analyze --fixtures $R/i1-fixtures.json --run $R/i1-run.json --out $R/i1-verdict.json > $R/i1-analyze.log 2>&1; a=$?; st "END i1-analyze rc=$a"
[ $a = 5 ] && { st "STOP: I1 void"; exit 5; }
idle
for arm in new2 new1; do
  run_leg i3-$arm "m87_s1_served.py capacity" .venv-bench/bin/python benchmark/bench/m87_s1_served.py capacity --arm $arm --arm-worktree $R/arms/$arm --proof $R/proof.json --capacity $R/i3-capacity.json --calibration $R/i1-run.json --out $R/i3-$arm.json
  idle
done
for arm in old new1 new2 new4; do
  run_leg i2-$arm "m87_s1_served.py run" .venv-bench/bin/python benchmark/bench/m87_s1_served.py run --arm $arm --arm-worktree $R/arms/$arm --proof $R/proof.json --schedule $R/i2-schedule.json --out $R/i2-$arm.json
  [ $arm != new4 ] && idle
done
.venv-bench/bin/python benchmark/bench/m87_s1_served.py compare --old $R/i2-old.json --new1 $R/i2-new1.json --new2 $R/i2-new2.json --new4 $R/i2-new4.json --schedule $R/i2-schedule.json --proof $R/proof.json --out $R/i2-verdict.json > $R/i2-compare.log 2>&1; st "END i2-compare rc=$?"
st "CHAIN DONE"
