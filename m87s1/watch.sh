#!/bin/zsh
# watch <pid> <log>: every 5 min, the process state, power and the run log's tail, until the pid exits.
pid=$1; log=$2; out=$3
while kill -0 $pid 2>/dev/null; do
  { date -u +%FT%TZ; ps -o pid,etime,rss -p $pid | tail -1; pmset -g batt | grep -o "'[A-Za-z ]*'\|[0-9]*%"; tail -2 $log 2>/dev/null; echo ---; } >> $out
  sleep 300
done
echo "$(date -u +%FT%TZ) pid $pid exited" >> $out
