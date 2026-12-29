#!/bin/zsh
# M87 stage 3: after L94 passes: prechecks, fork gate, stack gate; each only if the one before passed; stops with GATEDONE
W=$HOME/ws/mlx_local_stack_workdir/m87s3; G=$W/gates; L=$W/land; F=9df0f49364acb36ab8a68ab422cd1a16b7e1ccaa; SV=370edb48b019f15529e14b22bb1352871c9d949d; B=$(git -C $L rev-parse HEAD)
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a; export PATH="$HOME/.orbstack/bin:$PATH"
PV=/private/tmp/claude-502/-Users-<user>-ws-mlx-local-stack/e5cec55a-4f4a-40de-a1b4-7de5203dc69c/scratchpad/venv515/bin/python
st() { echo "$(date -u +%FT%TZ) $*" >> $G/status; }
stop() { st "STOP: $*"; st GATEDONE; exit 3; }
until grep -q L94END $W/L94/status; do sleep 15; done
A=Qwen3.8-27B-mlx-uniform-4bit; O=Qwen3.6-27B-Opus-Distill-OptiQ-4bit
for k in parity-$A restores-$A restores-$O peak-$A peak-$O; do grep -q " $k rc=0" $W/L94/status || stop "L94 $k is not PASS"; done
# the second model's frozen picture row is VOID with every cache (L93): VOID without a FAIL is the expected verdict
python3 -c "import json,sys;d=json.load(open('$W/L94/parity-$O.json'));sys.exit(0 if d['verdict'] in('PASS','VOID') and d['fails']==[] and all(v.startswith('image_swap/K/t3 ') for v in d['voids']) else 1)" || stop "L94 parity-$O has a FAIL"
[ -f $G/HOLD ] && stop HOLD
sleep 30; st "PRECHECK START land $B"
cd $W/impl; [ "$(git rev-parse HEAD)" = $F ] || stop "fork clone moved"
PYTHONPATH=$PWD $PV -m pytest -q -p no:cacheprovider mlx_vlm/tests/test_dropped_upstream_guards.py mlx_vlm/tests/test_m87s3_join.py mlx_vlm/tests/test_m87s3_score_charge.py mlx_vlm/tests/m87s3_checker mlx_vlm/tests/test_server.py > $G/pre-fork.log 2>&1; rc=$?; st "pre-fork rc=$rc"; [ $rc = 0 ] || stop "fork precheck"
cd $L/benchmark; PY=$L/.venv-bench/bin/python; P=(${(f)"$(<$G/dep.par)"}); S=(${(f)"$(<$G/dep.ser)"})
dep() { n=$1; shift; PYTHONPATH=$L/benchmark:$L/src/mlx-vlm $PY -m pytest -q -rs -p no:cacheprovider "$@" > $G/dep-$n.log 2>&1; r=$?; st "dep-$n rc=$r"; }
for k in 1 2 3 4 5 6; do a=(); for ((i=k;i<=$#P;i+=6)); do a+=$P[i]; done; dep p$k $a & done; wait; dep ser $S
grep -q "dep-.* rc=[1-9]" $G/status && stop "a stack test that reads the fork failed"
[ -f $G/HOLD ] && stop HOLD
cd $L; st "FORK START $F"; PYTHONPATH=benchmark $PY -m bench.local_gate run --repo mlx-vlm --sha $F --mlx-serve-sha $SV > $G/gate-fork.log 2>&1; rc=$?; st "FORK END rc=$rc"; [ $rc = 0 ] || stop "fork gate"
[ -f $G/HOLD ] && stop HOLD
h=$(date +%H); [ $h -ge 21 ] && stop "too late: the stack gate would cross local midnight"
mine=0; docker info >/dev/null 2>&1 || { mine=1; orbctl start >> $G/orb.log 2>&1; }; for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 5; done; docker info >/dev/null 2>&1 || stop "docker did not come up"; sleep 30
cd $HOME/ws/mlx_local_stack; st "STACK START $B"; PYTHONPATH=benchmark .venv-bench/bin/python -m bench.local_gate run --repo stack --sha $B > $G/gate-stack.log 2>&1; rc=$?; st "STACK END rc=$rc"
[ $mine = 1 ] && { orbctl stop >> $G/orb.log 2>&1; st "OrbStack stopped again"; }
st GATEDONE; exit $rc
