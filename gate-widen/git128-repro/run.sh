#!/bin/bash
R=$STACK_WORKDIR/gate-widen/git128-repro
cd $R/tree/benchmark
for round in 1 2 3 4 5; do
  for i in $(seq 1 16); do
    mkdir -p $R/tmp/r$round-$i
    TMPDIR=$R/tmp/r$round-$i STACK_WORKDIR=$R/tmp/r$round-$i $STACK_REPO/.venv-bench/bin/python -m pytest -q -p no:cacheprovider --basetemp $R/tmp/r$round-$i/bt bench/tests/s34_aa_panel/test_aa_r1_a8.py > $R/r$round-$i.log 2>&1 &
  done
  wait
  echo "round $round: $(grep -l -E 'failed|error' $R/r$round-*.log | wc -l) failing of 16"
done
grep -h "REPRO" $R/*.log | sort | uniq -c | head
