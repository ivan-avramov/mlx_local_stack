#!/bin/zsh
cd $HOME/ws/mlx_local_stack_workdir/m87s3
until grep -q CHAIN1END chain1.status; do sleep 10; done; sleep 60
zsh A3/leg.sh rep45b rep45b wide > A3/leg-rep45b.out 2>&1; echo "$(date -u +%FT%TZ) rep45b rc=$?" >> chain2.status
echo CHAIN1END >> chain2.status
