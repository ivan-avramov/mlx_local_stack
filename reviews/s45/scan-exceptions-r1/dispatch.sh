#!/bin/zsh
R=$1; m=$2; name=$3
cd $R/checkout
start=$(date +%s)
perl -e 'alarm shift; exec @ARGV or exit 127' 3600 cursor-agent -p --trust --mode ask --model $m --output-format text "$(cat $R/brief.md)" > $R/out/$name.md 2> $R/out/$name.err
rc=$?
echo "$name model=$m rc=$rc secs=$(( $(date +%s) - start ))" > $R/out/$name.status
exit $rc
