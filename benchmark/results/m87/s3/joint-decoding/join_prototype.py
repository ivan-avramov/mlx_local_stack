"""Prototype: peak memory of join/filter of BatchTurboQuantKVCache, today against layer by layer. Unit: one full-length row."""
import sys, mlx.core as mx
from mlx_vlm import turboquant as tq
L,H,D,CAP=16,8,256,65536
def row(tokens,seed):
    out=[]
    for l in range(L):
        c=tq.BatchTurboQuantKVCache([0],4,prealloc_tokens=CAP)
        mx.random.seed(seed*100+l)
        c.update_and_fetch(mx.random.normal((1,H,tokens,D)),mx.random.normal((1,H,tokens,D)))
        mx.eval(c.keys,c.values); out.append(c)
    return out
def used(g):
    import hashlib, numpy as np
    h=[]
    r=[]
    for c in g:
        for s in (c.keys,c.values): r+= [s.norms[...,:c._idx],s.indices[...,:c._idx,:]]
        r+=[c.left_padding,c.offset]
        for x in r:
            y=mx.contiguous(x); mx.eval(y); h.append(hashlib.sha256(np.array(y.astype(mx.float32) if y.dtype==mx.bfloat16 else y).tobytes()).hexdigest()); del y
        r=[]
    return h
def ev(g): mx.eval([x for c in g for x in (c.keys,c.values,c.left_padding,c.offset)])
def step(g):
    n=g[0].left_padding.shape[0]
    for c in g: c.update_and_fetch(mx.ones((n,H,1,D)),mx.ones((n,H,1,D)))
    ev(g)
def join(a,b,lazy):
    for i in range(L):
        a[i].extend(b[i]); b[i]=None
        if not lazy: mx.eval(a[i].keys,a[i].values); mx.clear_cache()
def filt(g,keep,lazy):
    k=mx.array(keep,mx.int32)
    for c in g:
        c.filter(k)
        if not lazy: mx.eval(c.keys,c.values); mx.clear_cache()
def run(lazy):
    base=mx.get_active_memory(); g=row(9000,1); unit=mx.get_active_memory()-base; res=[]
    for n,t in ((2,5000),(3,12000)):
        b=row(t,n); mx.clear_cache(); mx.reset_peak_memory(); join(g,b,lazy); del b; step(g)
        res.append((f"join to {n}",(mx.get_peak_memory()-base)/unit,(mx.get_active_memory()-base)/unit))
    snap=[used(g)]
    for keep in ([0,1],[0]):
        mx.clear_cache(); mx.reset_peak_memory(); filt(g,keep,lazy); step(g)
        res.append((f"leave to {len(keep)}",(mx.get_peak_memory()-base)/unit,(mx.get_active_memory()-base)/unit)); snap.append(used(g))
    return unit,res,snap
mx.set_cache_limit(0)
u,r1,s1=run(True); _,r2,s2=run(False)
print(f"one row = {u/2**30:.2f} GiB, {L} layers")
for a,b in zip(r1,r2): print(f"{a[0]:12s} today peak {a[1]:.2f} after {a[2]:.2f} | layer by layer peak {b[1]:.2f} after {b[2]:.2f}")
print("used rows equal:",s1==s2, len(s1), 'snapshots of', len(s1[0]), 'arrays; distinct', len({h for s in s1 for h in s}))
