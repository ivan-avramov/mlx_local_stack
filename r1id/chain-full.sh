#!/bin/zsh
# R1 served identity, certifying chain on the v0.4.1 instrument (704e2fc62+): after the diagnostic smokes and the designer's GO
# (panel verify read): prove (schema /2), freeze, V --limit 1 smoke (L47), then the full model-major run and compare.
set -u
R=${0:A:h}; S=$STACK_REPO; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
st() { echo "$(date -u +%FT%TZ) $*" >> $R/chain.status; }
while ! grep -q "SMOKE4 DONE" $R/chain.status 2>/dev/null || [ ! -f $R/GO ]; do sleep 60; done
I=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity)
C=$R/cert; mkdir -p $C
st "CERT start (instrument $(git -C $S rev-parse --short HEAD))"
$I prove-arms --base 34a55cf95ef7ce3e3d769609f5dda87e9a51ff27 --arms-dir $R/arms2 --out $C/proof.json > $C/prove.log 2>&1 || { st "STOP cert prove rc=$?"; exit 2; }
SSL_CERT_FILE=$R/system-ca.pem REQUESTS_CA_BUNDLE=$R/system-ca.pem $I freeze --base 34a55cf95ef7ce3e3d769609f5dda87e9a51ff27 --arms-dir $R/arms2 --out $C/fixtures.json > $C/freeze.log 2>&1 || { st "STOP cert freeze rc=$?"; exit 2; }
st "cert proof + fixtures written"
leg() {   # leg <name> <arm> <model> [extra...]
  local name=$1 arm=$2 m=$3; shift 3
  for p in 8000 8092; do if lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1; then st "REFUSE $name: :$p busy"; exit 2; fi; done
  st "START $name (power $(pmset -g ac | awk '/Wattage/{print $3}') battery $(pmset -g batt | grep -o '[0-9]*%'))"
  $I run --arm $arm --arm-worktree $R/arms2/$arm --fixtures $C/fixtures.json --proof $C/proof.json --out $C/$name.json --models "$m" "$@" > $C/$name.log 2>&1
  local rc=$?; st "END $name rc=$rc"; [ $rc = 0 ] || { st "STOP after $name"; exit $rc; }
}
V=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed
leg smoke-today today $V --limit 1; leg smoke-r1 r1 $V --limit 1
$I compare --fixtures $C/fixtures.json --proof $C/proof.json --today $C/smoke-today.json --r1 $C/smoke-r1.json --out $C/smoke-verdict.json --smoke > $C/smoke-compare.log 2>&1; rc=$?
st "END cert smoke-compare rc=$rc"; case $rc in 7) ;; *) st "STOP: cert smoke compare rc=$rc (expected 7 SMOKE; designer looks)"; exit $rc;; esac
T=(); X=()
for m in $V Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit Ornith-1.0-35B-mlx-uniform-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit mlx-community/Qwen2.5-1.5B-Instruct-4bit; do
  n=${m:t}; leg full-today-$n today $m; leg full-r1-$n r1 $m; T+=($C/full-today-$n.json); X+=($C/full-r1-$n.json)
done
$I compare --fixtures $C/fixtures.json --proof $C/proof.json --today $T --r1 $X --out $C/verdict.json > $C/compare.log 2>&1
st "END cert compare rc=$?"; st "CERT DONE"
