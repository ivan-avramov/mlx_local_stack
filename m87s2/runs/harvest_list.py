import hashlib, subprocess
from pathlib import Path
R=Path("$STACK_WORKDIR"); W=R/"m87s2"; M=Path("$STACK_REPO")
h=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
seen={h(p) for p in (M/"benchmark/results/m87/s2").rglob("*") if p.is_file()}
c=[]
c+=sorted((W/"harvest").rglob("*"))
c+=sorted(p for p in (W/"runs").rglob("*") if "smoke" not in p.parts and "cap0" not in p.parts and p.suffix not in (".pyc",))
c+=sorted(p for p in (W/"off").iterdir()); c+=sorted((W/"probe").glob("*.py")); c+=sorted((W).glob("*.py"))
for a in list((W/"arms").iterdir())+list((W/"off/arms").iterdir()): c+=sorted((a/"logs").rglob("*")) if (a/"logs").is_dir() else []
for d in "A AC B BC C C2 CC D I IC IP S SC".split(): c+=sorted((W/d).glob("*report*.md"))+sorted((W/d).glob("brief*.md"))
c+=sorted((W/"V").glob("brief*.md"))+sorted((W/"V/raw").glob("*.md"))
for d in ("spec-r1","spec-r2","spec-r3"): c+=sorted((W/d).rglob("*.md"))
c+=[p for p in sorted((R/"reviews/s45").rglob("*")) if "checkout" not in p.parts]
out=[]; dup=0; n=0
for p in c:
    if "snap" in p.parts or not p.is_file() or p.is_symlink() or p.stat().st_size==0: continue
    x=h(p)
    if x in seen: dup+=1; continue
    seen.add(x); out.append(str(p.relative_to(R))); n+=p.stat().st_size
(W/"harvest_list.txt").write_text("\n".join(out)+"\n"); print(len(out),"files",n/1e6,"MB; duplicates left out",dup)
