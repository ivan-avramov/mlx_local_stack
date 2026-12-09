#!/bin/zsh
set -eu
strip=(${(f)"$(env | grep -oE '^(CLAUDE[A-Z0-9_]*|AI_AGENT|ANTHROPIC_[A-Z0-9_]*|ITERM_[A-Z0-9_]*|TERM_SESSION_ID)=' | tr -d '=' | sort -u)"})
for v in $strip; do unset $v; done
cd $STACK_REPO
exec $STACK_REPO/benchmark/results/m76/carry-over-s34/run_carry_over_s34.sh $STACK_WORKDIR/worktrees/s34-co-old $STACK_WORKDIR/worktrees/s34-merge-apc
