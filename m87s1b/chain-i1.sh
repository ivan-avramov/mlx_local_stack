#!/bin/zsh
# L31: certified I1 on mlx-vlm 274a5fe0 with the v0.2.6 instrument (45a332cc5). Gate: no pytest, quiet, 140 W, battery >= 80 %.
set -u
R=${0:A:h}; S=$STACK_REPO; O=$STACK_WORKDIR/m87s1; F=$STACK_WORKDIR/wt-mlx-vlm-m87s1; cd $S
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
if pgrep -f pytest >/dev/null; then st "REFUSE i1: pytest running"; exit 2; fi
w=$(pmset -g ac | awk '/Wattage/{print $3}'); b=$(pmset -g batt | grep -o '[0-9]*%' | tr -d %)
if [ "$w" != "140W" ] || [ "${b:-0}" -lt 80 ]; then st "REFUSE i1 power wattage=$w battery=$b"; exit 2; fi
st "START i1 (wattage=$w battery=$b)"
( PYTHONPATH=$F .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py run --proof $R/proof.json --fixtures $R/i1-fixtures.json --out $R/i1-run.json > $R/i1-run.log 2>&1; echo $? > $R/i1-run.rc ) &
p=$!; sleep 20; cp=$(pgrep -f "m87_s1_transient.py run" | head -1); [ -n "$cp" ] && $R/watch.sh $cp $R/i1-run.log $R/i1-run.watch &
wait $p; rc=$(cat $R/i1-run.rc); st "END i1 rc=$rc"
[ $rc = 0 ] && { PYTHONPATH=$F .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py analyze --help >/dev/null 2>&1; }
exit $rc
