#!/bin/zsh
cd $STACK_WORKDIR/gate-widen/scan-census/tree/benchmark
export SCAN_CENSUS_OUT=$STACK_WORKDIR/gate-widen/scan-census/census.jsonl STACK_WORKDIR=$STACK_WORKDIR/gate-widen/scan-census/wd TMPDIR=$STACK_WORKDIR/gate-widen/scan-census/tmp DOCKER_HOST=unix:///nonexistent/census.sock
export PYTHONPATH=$STACK_WORKDIR/gate-widen/scan-census/packages:$STACK_WORKDIR/gate-widen/scan-census/plugin
start=$(date +%s)
$STACK_REPO/.venv-bench/bin/python -m pytest -q -p no:cacheprovider -p scancensus -p xdist -n 16 --dist loadfile --basetemp $STACK_WORKDIR/gate-widen/scan-census/tmp/bt $(cat $STACK_WORKDIR/gate-widen/scan-census/approved.txt) > $STACK_WORKDIR/gate-widen/scan-census/pytest.log 2>&1
rc=$?
echo "rc=$rc wall=$(( $(date +%s) - start ))s" > $STACK_WORKDIR/gate-widen/scan-census/done
exit $rc
