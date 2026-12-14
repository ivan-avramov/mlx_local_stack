#!/bin/zsh
cd $STACK_REPO
export STACK_WORKDIR=$STACK_WORKDIR PATH=$HOME/.orbstack/bin:$PATH
SHA=de37caa34b9f7cf003f22bc536650c8552e3061a
power_ok() { pmset -g ac | grep -q 'Wattage = 140W' && [[ $(pmset -g batt | grep -o '[0-9]*%' | tr -d %) -ge 80 ]]; }
wait_power() { until power_ok; do echo "$(date +%H:%M:%S) waiting for 140 W AC and battery >= 80 %" >> $STACK_WORKDIR/gate-widen/validation/queue.status; python3 -c 'import time;time.sleep(300)'; done; }
step() { local name=$1; shift; wait_power; echo "$name start $(date +%H:%M:%S)" >> $STACK_WORKDIR/gate-widen/validation/queue.status; "$@" > $STACK_WORKDIR/gate-widen/validation/$name.log 2>&1; echo "$name rc=$? $(date +%H:%M:%S)" >> $STACK_WORKDIR/gate-widen/validation/queue.status; }
G="scripts/clean_agent_env.sh env PYTHONPATH=benchmark STACK_WORKDIR=$STACK_WORKDIR PATH=$HOME/.orbstack/bin:/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin .venv-bench/bin/python"
step gate1 ${=G} -m bench.local_gate run --repo stack --sha $SHA
step gate2 ${=G} -m bench.local_gate run --repo stack --sha $SHA
step gate3 ${=G} -m bench.local_gate run --repo stack --sha $SHA
step reference ${=G} -m bench.local_gate reference --sha $SHA
step seeded ${=G} /private/tmp/claude-502/s/282331599266/scratchpad/validate_run.py $STACK_REPO $SHA $STACK_WORKDIR/gate-widen/validation/seeded-7 16 7
step oversub ${=G} /private/tmp/claude-502/s/282331599266/scratchpad/validate_run.py $STACK_REPO $SHA $STACK_WORKDIR/gate-widen/validation/oversub-24 24
echo done >> $STACK_WORKDIR/gate-widen/validation/queue.status
