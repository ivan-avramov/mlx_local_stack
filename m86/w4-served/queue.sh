#!/bin/zsh
cd $STACK_REPO
export STACK_WORKDIR=$STACK_WORKDIR
P=".venv-bench/bin/python benchmark/bench/m86_w4_served.py"
step() { local name=$1; shift; eval "$P $@" > $STACK_WORKDIR/m86/w4-served/$name.log 2>&1; local rc=$?; echo "$name rc=$rc $(date +%H:%M:%S)" >> $STACK_WORKDIR/m86/w4-served/queue.status; return $rc; }
step make-arms make-arms --out-dir $STACK_WORKDIR/m86/w4-served/arms || exit 1
step prove prove-arms --arms-dir $STACK_WORKDIR/m86/w4-served/arms --out $STACK_WORKDIR/m86/w4-served/proof.json || exit 1
step freeze freeze --out $STACK_WORKDIR/m86/w4-served/fixtures.json || exit 1
for a in x v vt; do step run-$a run --arm $a --arm-worktree $STACK_WORKDIR/m86/w4-served/arms/$a --fixtures $STACK_WORKDIR/m86/w4-served/fixtures.json --proof $STACK_WORKDIR/m86/w4-served/proof.json --out $STACK_WORKDIR/m86/w4-served/$a.json || exit 1; done
step compare compare --x $STACK_WORKDIR/m86/w4-served/x.json --v $STACK_WORKDIR/m86/w4-served/v.json --vt $STACK_WORKDIR/m86/w4-served/vt.json --fixtures $STACK_WORKDIR/m86/w4-served/fixtures.json --proof $STACK_WORKDIR/m86/w4-served/proof.json --out $STACK_WORKDIR/m86/w4-served/verdict.json
echo done >> $STACK_WORKDIR/m86/w4-served/queue.status
