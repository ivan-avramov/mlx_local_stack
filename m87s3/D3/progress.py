import json,glob,os,collections
T={}
for arm in('shipped','apc'):
    W=os.path.expanduser(f'~/ws/mlx_local_stack_workdir/m87s3/tg1-{arm}-long/')
    for f in glob.glob(W+'*/*.jsonl'):
        for l in open(f):
            if l.strip():
                d=json.loads(l)
                if 'id' in d and 'passed' in d: T[arm,f.split('/')[-2],'go' if '_go' in f else 'python',d['id']]=d
A={k[1:]:v for k,v in T.items() if k[0]=='apc'}; c=collections.Counter(); ws=wa=0; bad=[]
for k,v in sorted(A.items()):
    s=T.get(('shipped',)+k); c[k[:2]]+=1; c['pass']+=bool(v['passed'])
    if not v['passed']: bad.append((k,v.get('nonconv_kind'),v.get('termination'),s and s['passed']))
    if s: ws+=s['wall_s']; wa+=v['wall_s']
print(dict(c),'not passed',bad,'wall shipped %.0f apc %.0f on the same tasks'%(ws,wa))
