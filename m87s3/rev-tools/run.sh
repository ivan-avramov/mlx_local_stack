#!/bin/zsh
D=~/ws/mlx_local_stack_workdir/m87s3/rev-tools
go() { cd $D/$4; perl -e 'alarm shift; exec @ARGV or exit 127' 2400 cursor-agent -p --trust --mode ask --model $2 --output-format text "$(cat $D/$3)" > $D/raw/$1.md 2> $D/raw/$1.err; echo "$1 exit $? $(date +%T)" >> $D/raw/status.txt; }
go sol gpt-6.2-sol-high brief.md snap & go glm glm-5.2-high brief.md snap & wait; echo ALLDONE >> $D/raw/status.txt
