"""What a joined group really takes beside its caches, by width: decode step, embeddings, one layer's join. Real weights, in-process; padded rows stand for long ones."""
import json,sys,os,random
os.environ.update(MLX_VLM_ATTENTION_POLICY='fused_v1',MLX_VLM_TQ4_ATTENTION='m72_v1',TQ_KV_QUANT_MODE='mse',MAX_KV_SIZE='262144',KV_PREALLOC_TOKENS='262144')
import mlx.core as mx
from mlx_vlm import load
from mlx_vlm.generate import ar
G=1e9; out=[]
def say(**k): out.append(k); print(json.dumps(k),flush=True)
mx.set_cache_limit(1<<30)
model,proc=load(sys.argv[1]); tok=getattr(proc,'tokenizer',proc); mx.synchronize(); mx.eval(model.parameters())
class Never:
    def __call__(s,t): return False
    def add_eos_token_ids(s,i): pass
tok.stopping_criteria=Never(); rnd=random.Random(5)
for n in (8192,32768,131072,258048):
    ids=mx.array([[rnd.randrange(1000,50000) for _ in range(n)]]); mx.eval(ids); mx.synchronize(); a=mx.get_active_memory(); mx.reset_peak_memory()
    e=model.get_input_embeddings(ids,None); d={k:v for k,v in e.to_dict().items() if v is not None}; mx.eval(d); mx.synchronize()
    say(what='embed',tokens=n,held=round((mx.get_active_memory()-a)/G,3),peak=round((mx.get_peak_memory()-a)/G,3),dtypes={k:str(v.dtype)+str(v.shape) for k,v in d.items() if isinstance(v,mx.array)}); del e,d
eng=ar.BatchGenerator(getattr(model,'language_model',model),proc,stop_tokens=set(),kv_prealloc_tokens=262144,prefill_step_size=512,greedy_sampling=True,manage_wired_limit=False,kv_bits=4,kv_quant_scheme='turboquant',quantized_kv_start=0)
def add(n):
    ids=[rnd.randrange(1000,50000) for _ in range(n)]; k={a:b for a,b in model.get_input_embeddings(mx.array([ids]),None).to_dict().items() if b is not None}; eng.insert([ids],max_tokens=[4000],prompt_kwargs=[k])
    want=len(eng._generation_batch.uids)+1
    while len(eng._generation_batch.uids)<want: eng.decode_step(); eng.prefill_step()
for N,n in ((1,1500),(2,900),(3,600)):
    add(n)
    for w in (4096,32768,65536,131072,258048):
        b=eng._generation_batch; mx.synchronize()
        for c in b.prompt_cache:
            if hasattr(c,'_idx') and hasattr(c,'left_padding'):
                shift=w-c._idx
                c._idx=w; c.left_padding=c.left_padding+shift
                if hasattr(c,'_refresh_fused_attention_eligibility'): c._refresh_fused_attention_eligibility()
        for _ in range(2): eng.decode_step()
        mx.synchronize(); a=mx.get_active_memory(); mx.reset_peak_memory()
        for _ in range(3): eng.decode_step()
        mx.synchronize(); say(what='decode step',rows=N,width=w,peak=round((mx.get_peak_memory()-a)/G,3),kinds=sorted({type(c).__name__ for c in b.prompt_cache}))
    # back to the true width, so that the next join is an ordinary one
    for c in eng._generation_batch.prompt_cache:
        if hasattr(c,'_idx') and hasattr(c,'left_padding'):
            m=int(c.left_padding.min().item()); m=min(m,c._idx-2000); c._idx-=m; c.left_padding=c.left_padding-m
json.dump(out,open(sys.argv[2],'w'),indent=1)
