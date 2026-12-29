#!/bin/zsh
cd $HOME/ws/mlx_local_stack_workdir/m87s3
zsh A3/leg.sh rep45 rep45 wide > A3/leg-rep45.out 2>&1
echo "$(date -u +%FT%TZ) rep45 rc=$?" >> chain1.status
sleep 60
zsh D3/smoke.sh > D3/smoke.out 2>&1
echo "$(date -u +%FT%TZ) smoke rc=$?" >> chain1.status
echo CHAIN1END >> chain1.status
