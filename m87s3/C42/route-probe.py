# the real peak of one attention step of a lone TQ4 chat, by the function the model calls (models/base.py), baseline read after a full flush
import mlx.core as mx, mlx_vlm.turboquant as tq
from mlx_vlm.models import base
from mlx_vlm.turboquant import TurboQuantKVCache
names=[]; 
for n in ('_mse_prefill_decomposed','mse_prefill','quantized_attention','decode_attention','_fused_mse_attention','dequantize'):
    f=getattr(TurboQuantKVCache,n,None)
    if f: setattr(TurboQuantKVCache,n,(lambda f,n:(lambda *a,**k:(names.append(n),f(*a,**k))[1]))(f,n))
dt=mx.bfloat16; heads,kv,dim=24,4,256
for keys in (8192,32768,131072):
  c=TurboQuantKVCache(bits=4)
  for i in range(0,keys,8192):
      x=mx.random.normal((1,kv,8192,dim)).astype(dt); pk,pv=c.update_and_fetch(x,x); mx.eval(c.state)
  del x
  for rows in (1,3,64,512):
    for mask in ((None,) if rows==1 else ('causal',)):
      q=mx.random.normal((1,heads,rows,dim)).astype(dt); mx.eval(q)
      for warm in (0,1):
        names.clear(); mx.synchronize(); mx.clear_cache(); mx.eval(mx.zeros(1)); mx.synchronize(); mx.clear_cache(); b=mx.get_active_memory(); mx.reset_peak_memory()
        o=base.scaled_dot_product_attention(q,pk,pv,c,scale=1/16,mask=mask); mx.eval(o); mx.synchronize(); p=mx.get_peak_memory()-b; r=tuple(dict.fromkeys(names)); del o
      print(keys,rows,mask,'peak %.0f MB = %.2f B/score = %.2f B/KV element'%(p/1e6,p/(rows*heads*keys),p/(2*kv*keys*dim)),r,flush=True)
