#!/bin/zsh
cd $STACK_REPO
export STACK_WORKDIR=$STACK_WORKDIR
SHA=cbd8dfbe944f42f43c1fa9f8f1ad918af6fcae75
O=$STACK_WORKDIR/gate-widen/validation2
power_ok() { pmset -g ac | grep -q 'Wattage = 140W' && [[ $(pmset -g batt | grep -o '[0-9]*%' | tr -d %) -ge 80 ]]; }
wait_power() { until power_ok; do echo "$(date +%H:%M:%S) waiting for 140 W AC and battery >= 80 %" >> $O/queue.status; python3 -c 'import time;time.sleep(300)'; done; }
step() { local name=$1; shift; wait_power; echo "$name start $(date +%H:%M:%S)" >> $O/queue.status; "$@" > $O/$name.log 2>&1; echo "$name rc=$? $(date +%H:%M:%S)" >> $O/queue.status; }
G=(scripts/clean_agent_env.sh env PYTHONPATH=benchmark STACK_WORKDIR=$STACK_WORKDIR PATH=$HOME/.orbstack/bin:$HOME/.orbstack/bin:$HOME/.bun/bin:/opt/homebrew/opt/python/libexec/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.flutter_sdk/flutter/bin:/opt/homebrew/opt/go/libexec/bin:$HOME/ws/go/bin:/Library/TeX/texbin:/opt/homebrew/texlive/2017/bin/x86_64-darwin/:$HOME/.local/bin .venv-bench/bin/python)
V=/private/tmp/claude-502/s/282331599266/scratchpad/validate_run.py
step gate16 $G -m bench.local_gate run --repo stack --sha $SHA
step reference $G -m bench.local_gate reference --sha $SHA
step w8 $G $V $STACK_REPO $SHA $O/w8 8
step w12 $G $V $STACK_REPO $SHA $O/w12 12
echo done >> $O/queue.status
