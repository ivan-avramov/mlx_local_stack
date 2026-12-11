#!/bin/zsh
# S37-P25: run a command (a leg launcher, a lean router) without the environment an agent session adds.
# Agent shells export session variables (CLAUDE_CODE_*, CLAUDECODE, CLAUDE_*, ANTHROPIC_*) that a leg's receipt would record as
# the router's environment; one of them holds a dash-flattened home path, which the harvest's PII scan refuses (fail-closed).
# This wrapper removes exactly those names (printed to stderr, values never) and execs the command; nothing else changes.
# Usage: scripts/clean_agent_env.sh <command> [args...]
set -eu
if (( $# == 0 )); then
  print -u2 "usage: $0 <command> [args...]"
  exit 2
fi
typeset -a drop
for name in ${(k)parameters[(R)*export*]}; do
  case $name in
    CLAUDE*|ANTHROPIC_*) drop+=($name) ;;
  esac
done
if (( ${#drop} )); then
  print -u2 "clean_agent_env: removed ${#drop} agent-session variables: ${(j:, :)${(o)drop}}"
fi
typeset -a args
for name in $drop; do args+=(-u $name); done
exec env $args "$@"
