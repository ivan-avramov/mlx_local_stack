# transient of one dense attention prefill step, 32K keys: which dtype do the scores have? (seconds; diagnostic)
import mlx.core as mx
GB=1e9; N=32768; R=512
for name,H,KV,D in(('qwen3.x 27B',24,8,256),('32 heads of width 84',32,2,84),('24 heads of width 128',24,8,128)):
    for dt in(mx.bfloat16,mx.float16):
        q=mx.zeros((1,H,R,D),dt); k=mx.random.normal((1,KV,N,D)).astype(dt); v=mx.random.normal((1,KV,N,D)).astype(dt); mx.eval(q,k,v)
        full=R*H*N
        for mk in(None,'causal','bool'):
            m=mk if mk!='bool' else mx.tril(mx.ones((R,N),mx.bool_),N-R); 
            if mk=='bool': mx.eval(m)
            mx.clear_cache(); a0=mx.get_active_memory(); mx.reset_peak_memory()
            o=mx.fast.scaled_dot_product_attention(q,k,v,scale=D**-0.5,mask=m); mx.eval(o)
            print(name,dt,mk,'peak above start / (rows*heads*keys):',round((mx.get_peak_memory()-a0)/full,2),'bytes'); del o
