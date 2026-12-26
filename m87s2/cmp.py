import json,os,sys
from bench import m87_s2_served as M
W=os.path.expanduser('~/ws/mlx_local_stack_workdir/m87s2/runs/'); apc,leg,old,sch=sys.argv[1:5]
s,sha=M.load_schedule(W+sch); r={a:json.load(open(W+p)) for a,p in (('legacy',leg),('apc',apc),('old',old))}
v=M.compare(r,s,sha); print(apc,v['verdict'],'fails',len(v['fails'])); 
for f in v['fails']+['VOID '+x for x in v['voids']]: print('  ',f[:300])
L={x['rid']:x for x in r['legacy']['rows']}
for x in r['apc']['rows']:
    if x['rid'].split('/')[0] in('image_think','image_nothink','image_swap','video'):
        l=L[x['rid']]; m=x['memory'] or {}
        print(f"  {x['rid']:18} apc {x['cached_tokens']:4} leg {l['cached_tokens']:4} of {x['prompt_tokens']} {'EQUAL' if x['identity']==l['identity'] else 'differs'} {[q['route'] for q in x['routes']]} cuts {x.get('cuts')} {(x['reply'].get('content') or '')[:30]!r} | {(l['reply'].get('content') or '')[:30]!r} rec {[(q['kind'],q['tokens']) for q in m.get('records',[])]} unc {m.get('uncached')} loss {len(m.get('losses',[]))}")
