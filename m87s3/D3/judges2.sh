#!/bin/zsh
# The Claude judge again: same agent text as the project's blind-judge.md, given as the system prompt (the agent file is not visible outside the repository); no settings or CLAUDE.md loaded
set -u
. ~/.config/mlx_local_stack/config.sh; export STACK_WORKDIR POLYGLOT_DIR; R=$HOME/ws/mlx_local_stack; K=$STACK_WORKDIR/m87s3/D3; WS=$(head -1 $K/panel-stage.out)
st() { echo "$(date -u +%FT%TZ) $*" >> $K/panel.status; }
SP=$(awk 'n>=2; /^---$/{n++}' $R/.claude/agents/blind-judge.md); st "claude again START"
for b in $WS/batch*; do n=$(basename $b)
 ( cd $b; $R/scripts/clean_agent_env.sh claude -p --system-prompt "$SP" --setting-sources "" --strict-mcp-config --tools Read,Write --allowedTools Read,Write --model claude-opus-5-5 --output-format json \
   "Judge these packets in this order, all in $b: $(ls p*.md | tr '\n' ' '). For each packet pNNNN.md write the JSON it asks for to pNNNN.verdict.json in the same directory." > $K/panel-claude-$n.json 2> $K/panel-claude-$n.err < /dev/null; r=$?; st "claude2 $n rc=$r verdicts=$(ls $b | grep -c verdict)" ) &
done; wait; st CLAUDEEND
