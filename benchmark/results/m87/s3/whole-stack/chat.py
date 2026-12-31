"""chat.py <out.json> <k,k,...>: real OpenWebUI chats (saved chat, streamed answer, title / tags / follow-ups on, as the web page sends them) whose first
message is k thousand tokens long; the title model's memory after each."""
import json,os,sys,time,uuid
R=os.path.expanduser('~/ws/mlx_local_stack'); sys.path[:0]=[R+'/scripts/websearch',os.path.expanduser('~/ws/mlx_local_stack_workdir/m87s3/C42')]
import ledger, owui_e2e_gate as G
M='Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed'; api=G.login('http://localhost:3000','admin@a.a','admin'); sid=str(uuid.uuid4())
src=open(R+'/docs/lab-notebook.md',encoding='utf-8').read(); out=[]; at=int(time.time())%200000
def mem(port=8092):
    pid=[p for p,q in ledger.owners().items() if q==port]; u=ledger.usage(pid[0]) if pid else None; return (round(u.phys/1e9,2),round(u.life_max/1e9,2)) if u else None
print('start title model',mem(),flush=True)
for k in map(int,sys.argv[2].split(',')):
    q=src[at:at+k*3300]+'\n\nIn one short sentence: what kind of document is this?'; at+=k*3300
    chat,uid,aid=G.chat_payload(M,q,'New Chat'); cid=api.post('/api/v1/chats/new',{'chat':chat})['id']
    p=G.completion_payload(M,q,cid,aid,sid); p['background_tasks']={'title_generation':True,'tags_generation':True,'follow_up_generation':True}; p.setdefault('features',{})['web_search']=False
    t=time.time(); api.post('/api/chat/completions',p,timeout=1800); title=''
    while time.time()-t<1500:
        d=api.get(f'/api/v1/chats/{cid}'); m=G.assistant_message(d,aid); title=d.get('title')
        if m.get('done') and title not in ('New Chat',None) and m.get('followUps') is not None: break
        if m.get('done') and time.time()-t>1500: break
        if m.get('done'): 
            seen=globals().setdefault('_d',{}).setdefault(cid,time.time())
            if time.time()-seen>60: break
        time.sleep(1)
    out.append(dict(k=k,s=round(time.time()-t,1),title=title,done=m.get('done'),follow=len(m.get('followUps') or []),title_gb=mem(),worker_gb=mem(8091))); print(out[-1],flush=True); json.dump(out,open(sys.argv[1],'w'),indent=1)
