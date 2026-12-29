#!/bin/zsh
# A4's verdict by hand (E/run.sh named the second arm's files r1-m87s3-a4-today-<model>.json, so its own compare cannot find them)
set -u
A=${0:A:h}; cd $HOME/ws/mlx_local_stack
ms=(Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed Qwen3.8-27B-mlx-uniform-4bit Qwen3.6-27B-Opus-Distill-OptiQ-4bit Ornith-1.0-35B-mlx-uniform-4bit NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit Qwen2.5-1.5B-Instruct-4bit)
PYTHONPATH=benchmark .venv-bench/bin/python -m bench.r1_identity compare --fixtures $A/fixtures.json --proof $A/proof.json \
  --today $A/today-${^ms}.json --r1 $A/r1-m87s3-a4-today-${^ms}.json --out $A/verdict-by-hand.json; echo "rc=$?"
