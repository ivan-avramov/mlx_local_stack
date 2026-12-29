#!/bin/zsh
# D3 smoke: tg1 chain, shipped arm then APC arm (released library, provisional 45 GB / one hot slot), then check and compare
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"; export PATH="$HOME/.orbstack/bin:$PATH" STACK_WORKDIR
W=$STACK_WORKDIR/m87s3; K=$W/D3; M=Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed; CORE=4246dcbd9ca3c3f78b5b10d99f7c316897effb44
P=48e4dd55c68c1f69bf04025cde3a4a40c9122caae77322860abc4976d5b35873
st() { echo "$(date -u +%FT%TZ) $*" >> $K/smoke.status; }
st START
for c in shipped apc; do
  A=tg1ship; X=(--one-item-per-invocation); [ $c = apc ] && { A=tg1apc; X=(); }
  cd $W/arms/$A; st "$c START $(git rev-parse --short HEAD)"
  ./scripts/clean_agent_env.sh .venv-bench/bin/python benchmark/chains/c147/run_tg1_chain.py chain s1 reload --smoke --models $M --predictor mtp --cache $c $X \
    --probe-code-sha $P --frozen-prompt-date 'Sun Dec 27 2026' --campaign-core $CORE --out-root $W/tg1-$c-smoke > $K/chain-$c.out 2>&1 < /dev/null; rc=$?
  st "$c chain rc=$rc"; [ $rc -eq 0 ] || { st ALLDONE; exit $rc; }
  PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s3_tg1 check --root $W/tg1-$c-smoke --cache $c > $K/check-$c.out 2>&1; rc=$?
  st "$c check rc=$rc"
done
PYTHONPATH=benchmark .venv-bench/bin/python -m bench.m87_s3_tg1 compare --shipped $W/tg1-shipped-smoke --apc $W/tg1-apc-smoke --out $K/smoke-compare.json \
  --stack-commit $(git -C $W/arms/tg1ship rev-parse HEAD):$(git -C $W/arms/tg1apc rev-parse HEAD) > $K/compare.out 2>&1; st "compare rc=$?"
st ALLDONE
