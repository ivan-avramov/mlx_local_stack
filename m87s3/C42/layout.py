import glob,os,sys,collections
from pathlib import Path
import mlx.core as mx
from mlx_vlm import apc_serial as a
from mlx_vlm.utils import load_model
H=os.path.expanduser('~/.cache/huggingface/hub/')
for n,kw in (('Qwen3.8-27B-mlx-uniform-4bit',dict(kv_bits=4,kv_quant_scheme='turboquant',quantized_kv_start=0)),('NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit',{})):
    d=[d for d in glob.glob(H+f'models--*{n}/snapshots/*') if os.path.exists(d+'/config.json')][0]
    m=load_model(Path(d),lazy=True); seen=[]
    def size(cache,offset,cap):
        for p,leaf in a.cache_leaves(cache):
            k=getattr(leaf,'keys',None); seen.append((p,type(leaf).__name__,str(getattr(k,'dtype','')) if isinstance(k,mx.array) else type(k).__name__))
        return a.floor_bytes_from_cache(cache,offset,cap)
    acts=[]; f0=mx.fast.scaled_dot_product_attention
    def spy(q,k,v,**o): acts.append((q.shape,str(q.dtype),str(k.dtype),str(o.get('mask'))[:20] if not isinstance(o.get('mask'),mx.array) else ('array',str(o['mask'].dtype)))); return f0(q,k,v,**o)
    mx.fast.scaled_dot_product_attention=spy
    fl=a.measure_floor_bytes(m,262144,_size=size,**kw); mx.fast.scaled_dot_product_attention=f0
    print(n,'floor %.2f GiB'%(fl/2**30)); print('  ',collections.Counter((t,k) for _,t,k in seen)); print('   last:',seen[-3:]); print('   native attention calls:',collections.Counter(map(str,acts)).most_common(4))
    t=m.language_model; print('   activation bytes', a._score_bytes(m)); del m; mx.clear_cache()
