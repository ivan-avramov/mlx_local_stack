#!/bin/zsh
# repin.sh <mlx-vlm sha>: the arms of C 2, C 4, D 2 and D 3 on the final library; limit 42 in the APC ones (local arm commits, never main)
set -eu
W=${0:A:h:h}; N=$(git -C $W/impl rev-parse $1)
for a in arms/b2ship arms/b2apc D1/arms/r1; do A=$W/$a
  git -C $A/src/mlx-vlm fetch -q $W/impl m87/s3-join; git -C $A/src/mlx-vlm checkout -q --detach $N; git -C $A add src/mlx-vlm
  [ $a = arms/b2ship ] || { sed -i '' 's/^    apc_memory_limit_gb: 45$/    apc_memory_limit_gb: 42/' $A/main_models.yaml; git -C $A add main_models.yaml; }
  git -C $A commit -q --no-verify -m "chore(stack): M87 stage 3 arm ${a:t} on mlx-vlm ${N:0:8} (C510, C511; local arm commit, never main)

Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
  echo "$a $(git -C $A rev-parse --short HEAD) lib $(git -C $A rev-parse --short HEAD:src/mlx-vlm) limits: $(grep -c 'apc_memory_limit_gb: 42' $A/main_models.yaml || true) at 42, $(grep -c 'apc_memory_limit_gb: 45' $A/main_models.yaml || true) at 45; dirty: $(git -C $A status --short | tr '\n' ' ')"
done
