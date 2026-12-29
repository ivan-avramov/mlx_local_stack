#!/bin/zsh
# A3 (small and wide) on mlx-vlm 229a6ea9 (2 GiB allocator allowance), then part B blocks 1-5 on it
cd $HOME/ws/mlx_local_stack_workdir/m87s3; export PATH="$HOME/.orbstack/bin:$PATH"
zsh A3/leg.sh b2apc rep45c wide > A3/leg-rep45c.out 2>&1; rc=$?; echo "$(date -u +%FT%TZ) rep45c rc=$rc" >> chain3.status
[ $rc -eq 0 ] || { echo "CHAIN3END rc=$rc" >> chain3.status; exit $rc; }
zsh B2/run.sh 1 5; rc=$?; echo "$(date -u +%FT%TZ) B2 rc=$rc" >> chain3.status; echo "CHAIN3END rc=$rc" >> chain3.status
