#!/bin/zsh
# C393 (2): the old-vs-new stack carry-over check. Per arm worktree: a lean router (MLX_VLM_CACHE_SESSION_MAX=1, the arm's
# committed main_models.yaml), the greedy instrument over the fixed prompts + code prompts, then a verified stop.
set -u
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"
export STACK_WORKDIR
R=$STACK_REPO; OUT=$STACK_WORKDIR/m76/carry-over; WT=$STACK_WORKDIR/worktrees
export PATH=$HOME/.orbstack/bin:$PATH
free8000() { [ "$(lsof -nP -iTCP:8000 -sTCP:LISTEN 2>/dev/null | grep -c LISTEN)" = "0" ]; }
for arm in m76-g2-n16 m76-g2-x m76-g3-n16 m76-g3-x; do
  W=$WT/$arm
  free8000 || { echo "$(date -u +%FT%TZ) $arm: :8000 busy before start — abort"; exit 3; }
  echo "$(date -u +%FT%TZ) $arm: start router ($(git -C $W rev-parse --short HEAD); pins $(git -C $W submodule status | awk '{print substr($1,1,8)}' | tr '\n' ' '))"
  (cd $W && env -u CLAUDE_CODE_CHILD_NOTES_DIR MLX_VLM_CACHE_SESSION_MAX=1 MLX_SERVE_CONFIG=$W/main_models.yaml nohup uv run mlx-serve start > $OUT/$arm.router.log 2>&1 < /dev/null &)
  for i in $(seq 1 120); do free8000 || break; sleep 5; done
  free8000 && { echo "$(date -u +%FT%TZ) $arm: router never bound :8000 — abort"; exit 4; }
  echo "$(date -u +%FT%TZ) $arm: :8000 owner $(lsof -nP -iTCP:8000 -sTCP:LISTEN | awk 'NR>1{print $2}')"
  env -u CLAUDE_CODE_CHILD_NOTES_DIR $R/.venv-bench/bin/python $R/benchmark/spikes/m77_served_greedy.py --arm-registry $W/main_models.yaml \
      --corpus-root $WT/m76-g2-n16/src/mlx-vlm --prompts-file $R/benchmark/results/m76/carry-over/prompts.json \
      --lengths 30000,120000,500000 --prompts 1 --max-tokens 1024 --out $OUT/$arm.json > $OUT/$arm.instrument.log 2>&1
  rc=$?
  echo "$(date -u +%FT%TZ) $arm: instrument rc=$rc"
  $W/scripts/stack_stop.sh > $OUT/$arm.stop.log 2>&1; src=$?
  echo "$(date -u +%FT%TZ) $arm: stop rc=$src ($(tail -1 $OUT/$arm.stop.log))"
  [ $rc -eq 0 ] || { echo "$(date -u +%FT%TZ) $arm: instrument failed — abort"; exit 5; }
  [ $src -eq 0 ] || exit 6
done
for a in n16 x; do
  env -u CLAUDE_CODE_CHILD_NOTES_DIR $R/.venv-bench/bin/python $R/benchmark/spikes/m77_served_greedy.py --compare $OUT/m76-g2-$a.json $OUT/m76-g3-$a.json > $OUT/compare-$a.txt 2>&1
  echo "$(date -u +%FT%TZ) compare $a: rc=$? $(tail -1 $OUT/compare-$a.txt)"
done
