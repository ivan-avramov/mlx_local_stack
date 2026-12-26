#!/bin/zsh
# criterion 5: the shipped route with APC off, today's fork against M87 stage 2 (arms, proof, fixtures; CPU only)
W=$STACK_WORKDIR/m87s2; S=$STACK_REPO; O=$W/off; cd $S
set -a; . "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; set +a
B=175ace5df; B=$(git rev-parse $B); N=$(git -C ../mlx-vlm rev-parse m87/stage2); T=$(git rev-parse ${B}:src/mlx-vlm); V=$(git rev-parse ${B}:src/mlx-serve)
I=(env PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity)
P=(--base $B --today-vlm-sha $T --today-serve-sha $V --r1-vlm-sha $N --r1-serve-sha $V --r1-label r1-m87s2)
print -r -- "B=$B N=$N T=$T V=$V" > $O/pins.env
st() { echo "$(date -u +%FT%TZ) $*" >> $O/prep.status; }
$I make-arms $P --out-dir $O/arms > $O/make.log 2>&1 || { st "END make-arms rc=$?"; exit 2; }
$I prove-arms $P --arms-dir $O/arms --out $O/proof.json > $O/prove.log 2>&1 || { st "END prove rc=$?"; exit 2; }
$I freeze --base $B --arms-dir $O/arms --r1-label r1-m87s2 --out $O/fixtures.json > $O/freeze.log 2>&1; st "END freeze rc=$?"
