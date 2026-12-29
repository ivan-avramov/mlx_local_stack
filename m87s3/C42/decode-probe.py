# single-token and verify steps of a lone TQ4 chat up to the full length: peak above a flushed baseline, first and second call
import mlx.core as mx
from mlx_vlm.models import base
from mlx_vlm.turboquant import TurboQuantKVCache
dt=mx.bfloat16; heads,kv,dim=24,4,256; c=TurboQuantKVCache(bits=4); n=0
def flush():
    mx.synchronize(); mx.clear_cache(); mx.eval(mx.zeros(1)); mx.synchronize(); mx.clear_cache()
for stop in (65536,131072,196608,262144):
  while n<stop:
      x=mx.random.normal((1,kv,8192,dim)).astype(dt); pk,pv=c.update_and_fetch(x,x); mx.eval(c.state); n+=8192
  del x
  for rows in (1,3,512):
      q=mx.random.normal((1,heads,rows,dim)).astype(dt); mx.eval(q); r=[]
      for _ in range(3):
          flush(); b=mx.get_active_memory(); mx.reset_peak_memory(); o=base.scaled_dot_product_attention(q,pk,pv,c,scale=1/16,mask='causal' if rows>1 else None); mx.eval(o); mx.synchronize(); r.append(round((mx.get_peak_memory()-b)/1e6)); del o
      print(n,rows,'peak MB',r,flush=True)
