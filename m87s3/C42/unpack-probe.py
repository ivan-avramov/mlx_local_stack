# what unpacking one TQ4 layer really holds (diagnostic): bytes per K and V element, alone and followed by the attention step
import mlx.core as mx
from mlx_vlm.turboquant import TurboQuantKVCache
for keys in (8192,32768,131072):
  for rows in (1,64,512):
    dt=mx.bfloat16; heads,kv,dim=24,4,256
    c=TurboQuantKVCache(bits=4)
    for i in range(0,keys,8192):
        x=mx.random.normal((1,kv,8192,dim)).astype(dt); pk,pv=c.update_and_fetch(x,x); mx.eval(c.state)
    q=mx.random.normal((1,heads,rows,dim)).astype(dt); mx.eval(q); el=2*kv*keys*dim; sc=rows*heads*keys
    def peak(f):
        mx.synchronize(); mx.clear_cache(); b=mx.get_active_memory(); mx.reset_peak_memory(); o=f(); mx.eval(o); return mx.get_peak_memory()-b
    def un(): 
        a,b=c.dequantize(pk,pv); return a.astype(dt),b.astype(dt)
    def att():
        a,b=un(); return mx.fast.scaled_dot_product_attention(q,a,b,scale=1/16,mask='causal' if rows>1 else None)
    u,a=peak(un),peak(att); r=peak(lambda: c.prefill_attention(q,keys_state=pk,values_state=pv,scale=1/16,mask='causal') if rows>1 else c.decode_attention(q,keys_state=pk,values_state=pv,scale=1/16))
    print(keys,rows,'unpack alone %.1f B/element;'%(u/el),'with attention %.0f MB = scores 2B %.0f MB + %.1f B/element;'%(a/1e6,2*sc/1e6,(a-2*sc)/el),'route a lone chat takes: %.0f MB'%(r/1e6),flush=True)
