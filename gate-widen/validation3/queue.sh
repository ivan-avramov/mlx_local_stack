#!/bin/zsh
cd $STACK_REPO
export STACK_WORKDIR=$STACK_WORKDIR
SHA=518526aef44b3d076789ba7c2ccfe26490f1f83c
O=$STACK_WORKDIR/gate-widen/validation3
power_ok() { pmset -g ac | grep -q 'Wattage = 140W' && [[ $(pmset -g batt | grep -o '[0-9]*%' | tr -d %) -ge 80 ]]; }
wait_power() { until power_ok; do echo "$(date +%H:%M:%S) waiting for 140 W AC and battery >= 80 %" >> $O/queue.status; python3 -c 'import time;time.sleep(300)'; done; }
step() { local name=$1; shift; wait_power; echo "$name start $(date +%H:%M:%S)" >> $O/queue.status; "$@" > $O/$name.log 2>&1; echo "$name rc=$? $(date +%H:%M:%S)" >> $O/queue.status; }
G=(scripts/clean_agent_env.sh env PYTHONPATH=benchmark STACK_WORKDIR=$STACK_WORKDIR PATH=$HOME/.orbstack/bin:$HOME/.orbstack/bin:$HOME/.bun/bin:/opt/homebrew/opt/python/libexec/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.flutter_sdk/flutter/bin:/opt/homebrew/opt/go/libexec/bin:$HOME/ws/go/bin:/Library/TeX/texbin:/opt/homebrew/texlive/2017/bin/x86_64-darwin/:$HOME/.local/bin .venv-bench/bin/python)
V=$STACK_WORKDIR/gate-widen/validate_run.py
step gate16 $G -m bench.local_gate run --repo stack --sha $SHA
step reference $G -m bench.local_gate reference --sha $SHA
step shuffled16 $G $V $STACK_REPO $SHA $O/shuffled16 16 7
step gate-vlm $G -m bench.local_gate run --repo mlx-vlm --sha 3b60447119f6345487b49d8952930ca5e358e76c
step gate-serve $G -m bench.local_gate run --repo mlx-serve --sha 1c3a69f57d57cb2d51b45eb1bd526017105c3899
step over24 $G $V $STACK_REPO $SHA $O/over24 24
echo done >> $O/queue.status
