#!/bin/zsh
# watch <pid> <log> <out>: every 5 min the process state, AC wattage / voltage, battery and the run log's tail, until the pid exits.
pid=$1; log=$2; out=$3
while kill -0 $pid 2>/dev/null; do
  { date -u +%FT%TZ; ps -o pid,etime,rss -p $pid | tail -1; pmset -g ac | grep -E 'Wattage|Voltage' | tr -s ' ' | tr '\n' ' '; echo; pmset -g batt | grep -o "'[A-Za-z ]*'\|[0-9]*%" | tr '\n' ' '; echo; tail -2 $log 2>/dev/null; echo ---; } >> $out
  sleep 300
done
echo "$(date -u +%FT%TZ) pid $pid exited" >> $out
