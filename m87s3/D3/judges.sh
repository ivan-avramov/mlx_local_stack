#!/bin/zsh
# Both panel judges on the frozen packets: Cursor's GPT one by one, Claude Opus 5.5 as the blind-judge agent, one process per batch
set -u
. ~/.config/mlx_local_stack/config.sh; export STACK_WORKDIR POLYGLOT_DIR; R=$HOME/ws/mlx_local_stack; K=$STACK_WORKDIR/m87s3/D3; WS=$(head -1 $K/panel-stage.out); cd $R
st() { echo "$(date -u +%FT%TZ) $*" >> $K/panel.status; }
st START; claude --version > $K/panel-claude-version.txt
( .venv-bench/bin/python $K/panel.py cursor > $K/panel-cursor.out 2>&1; r=$?; st "cursor rc=$r" ) &
for b in $WS/batch*; do n=$(basename $b)
 ( cd $b; $R/scripts/clean_agent_env.sh claude -p --agent blind-judge --model claude-opus-5-5 --allowedTools Read Write --output-format json \
   "Judge these packets in this order, all in $b: $(ls p*.md | tr '\n' ' '). For each packet pNNNN.md write the JSON it asks for to pNNNN.verdict.json in the same directory." > $K/panel-claude-$n.json 2> $K/panel-claude-$n.err < /dev/null; r=$?; st "claude $n rc=$r verdicts=$(ls $b | grep -c verdict)" ) &
done; wait; st PANELEND
