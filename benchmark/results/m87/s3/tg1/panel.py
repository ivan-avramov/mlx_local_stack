"""panel.py export | cursor | stage | seal <client version> | score: the two-judge blind panel on tg1's both-pass tasks (M87 stage 3 D 3), shipped
cache against APC. Packets, rubric, leak check, order balance, judges, sealing and the length-adjusted score are bench.p426_panel's (axis tg1, "code");
"off" is the shipped cache, "on" is APC. Tasks whose final code is the same on both are counted as ties and not judged. Descriptive: not a gate."""
import collections,glob,hashlib,json,os,shutil,sys
from pathlib import Path
R=Path(os.path.expanduser('~/ws/mlx_local_stack')); sys.path.insert(0,str(R/'benchmark'))
from bench import p426_panel as P, m76_aa_panel as A, judge_pairwise as jp
SW=Path(os.environ['STACK_WORKDIR']); W=SW/'m87s3'; OUT=W/'D3'/'panel'; SESS=('s1','s2'); BUILD='s'
def ex(p): return Path(p.replace('$STACK_WORKDIR',str(SW)).replace('$HOME',os.path.expanduser('~')))
def rows(arm):
    T={}
    for s in SESS:
        for f in glob.glob(str(W/f'tg1-{arm}-long'/s/'*.jsonl')):
            for l in open(f):
                if l.strip():
                    d=json.loads(l)
                    if 'passed' in d: assert (s,d['id']) not in T; T[s,d['id']]=d
    return T
def side(d,entry,start,where):
    m=ex(d['final_tree']['manifest']); b=m.read_bytes(); assert hashlib.sha256(b).hexdigest()==d['final_tree']['manifest_sha256'],where
    man=json.loads(b); tree={}
    for rel,sha in man['files'].items():
        x=(m.parent/'objects'/sha).read_bytes(); assert hashlib.sha256(x).hexdigest()==sha,where; tree[rel]=x
    ev=ex(d['events_path']).read_bytes(); assert hashlib.sha256(ev).hexdigest()==d['evidence_sha256']['events'],where
    diff=P._a7_diff(entry,tree,sorted(set(man.get('missing',[]))-set(tree)),start,where); assert diff,where
    return diff,P._a7_response(diff,P._a7_tools(ev,where))
def export():
    if OUT.exists(): sys.exit('exported before')
    off,on=rows('shipped'),rows('apc'); assert set(off)==set(on); U=P._load_universe(R/P.UNIVERSE_REL)
    judges=P.load_judges(os.path.expanduser('~/.config/mlx_local_stack/judges.json'),'text')
    pairs,prompts,meta,same=[],{},[],[]
    for s in SESS:
        sel=[]
        for (t,i) in sorted(off):
            if t!=s: continue
            a,b=off[t,i],on[t,i]; assert a['passed'] is True and b['passed'] is True
            e=U[i]; st=P._StartTree(os.environ['POLYGLOT_DIR'],i,e); (da,ra),(db,rb)=side(a,e,st,f'shipped {t} {i}'),side(b,e,st,f'apc {t} {i}')
            if da==db: same.append(f'{t}/{i}'); continue
            sel.append((f'{s}/{i}',ra,rb)); prompts[f'{s}/{i}']=P._a7_task(e,st); meta.append({'item':f'{s}/{i}','session':s,'id':i,'len_off':len(da),'len_on':len(db)})
        pairs+=P.make_pairs(P.A7_MODEL_LABEL,sel,build=BUILD)
    OUT.mkdir(); r=P._a7_write_packets(pairs,[j['label'] for j in judges],prompts,OUT)
    files={x.relative_to(OUT).as_posix():P._sha(x) for x in sorted(OUT.rglob('*')) if x.is_file()}
    doc={'version':'m87-s3-tg1-panel','rubric':P.A7_RUBRIC,'rubric_sha256':P.rubric_sha(P.A7_RUBRIC),'judges':[{k:j.get(k) for k in('label','family','client','model')} for j in judges],'off':'shipped cache','on':'APC','items':meta,'identical':same,'both_pass':len(off),'files':files}
    (OUT/P.FROZEN_NAME).write_text(json.dumps(doc,indent=1,sort_keys=True)+'\n'); print(len(off),'tasks,',len(same),'identical,',len(meta),'pairs,',len(r),'packets')
def frozen():
    d=json.loads((OUT/P.FROZEN_NAME).read_text())
    for rel,sha in d['files'].items(): assert P._sha(OUT/rel)==sha,rel
    return d,P._sha(OUT/P.FROZEN_NAME)
def judge(d,client): return next(j for j in d['judges'] if j['client']==client)
def cursor():
    d,f=frozen(); j=judge(d,'cursor-agent'); print(P.run_cursor_judge(OUT.resolve(),j,runner=A._opaque_runner(f,j['label'],__import__('subprocess').run),frozen_sha=f))
def ws(d,f): return A._judge_ws_root()/A._opaque(f,judge(d,P.CLAUDE_JUDGE_CLIENT)['label'])
def stage():
    d,f=frozen(); l=judge(d,P.CLAUDE_JUDGE_CLIENT)['label']; w=ws(d,f); assert not w.exists()
    for r in P._read_manifest(OUT):
        if r['judge']==l: t=w/Path(r['path']).relative_to(l); t.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(OUT/r['path'],t)
    print(w); [print(b.name,len(list(b.glob('p*.md')))) for b in sorted(w.iterdir())]
def seal(v):
    d,f=frozen(); j=judge(d,P.CLAUDE_JUDGE_CLIENT); w=ws(d,f); n=0
    for r in P._read_manifest(OUT):
        if r['judge']!=j['label']: continue
        p=OUT/r['path']; c=w/Path(r['path']).relative_to(j['label']); b=c.with_name(r['pkt']+'.verdict.json'); assert P._sha(c)==P._sha(p),r['pkt']
        if b.exists() and not p.with_name(b.name).exists(): shutil.copyfile(b,p.with_name(b.name)); n+=1
    print(n,'collected',P._seal_frozen(OUT,d,j['label'],v))
def score():
    import math
    d,f=frozen(); L={i['item']:i for i in d['items']}; V=[]
    for r in P._read_manifest(OUT):
        p=OUT/r['path']; b=p.with_name(r['pkt']+'.verdict.json'); x=json.loads(b.read_text()) if b.exists() else {}
        if x: assert x['packet_sha']==P._sha(p) and x.get('frozen_sha',f)==f,r['pkt']
        V.append({**r,'choice':x.get('choice')})
    ok,bad=P.admit(V,[j['label'] for j in d['judges']]); out={'pairs':len(L),'identical':len(d['identical']),'admitted':len(ok),'excluded':{k:len(v) for k,v in bad.items()},'verdicts':sum(v['choice'] is not None for v in V),'planned':len(V)}
    def fit(rs,s):
        sc=P.item_scores(rs,build=BUILD); D=[{'item':i,'score':x['score'],'log_len_ratio':math.log(L[i]['len_on']/L[i]['len_off'])} for i,x in sc.items() if x['score'] is not None and i.startswith(s)]
        return P.length_adjusted(D) if D else None
    A_=[r for i in ok for r in ok[i]]
    for s in SESS: out[s]=fit(A_,s+'/')
    out['both']=fit(A_,'s'); out['by_judge']={j['label']:fit([r for r in A_ if r['judge']==j['label']],'s') for j in d['judges']}
    out['ties_share']=sum(r['choice']=='tie' for r in A_)/max(1,len(A_)); (W/'D3'/'panel-score.json').write_text(json.dumps(out,indent=1)+'\n'); print(json.dumps(out,indent=1))
globals()[sys.argv[1]](*sys.argv[2:])
