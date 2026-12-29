import os, sys
from pathlib import Path
os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, str(Path.cwd() / "benchmark"))
from bench import m87_s2_served as S, s34_carry_over as s34
m = "NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit"
_, entry = S.registry_model(Path("main_models.yaml"), m)
tok = s34.load_tokenizer(entry["hf_path"])
render = S.default_render(tok, entry)
w1, w2 = 40000, 6000
for i in range(30):
    rq = {r["rid"]: r for r in S.build_cases((w1, w2), True) if r["case"] == "crossing"}
    n1 = len(render(S.render_form(rq["crossing/L/t1"]["messages"], {}), None, True, True))
    n2 = len(render(S.render_form(rq["crossing/L/t2"]["messages"], {}), None, True, True))
    print(i, w1, w2, n1, n2)
    if S.CROSS_T1 - 4096 <= n1 <= S.CROSS_T1 and n2 >= S.CROSS_T2:
        print("OK")
        break
    w1 = max(1000, int(w1 * (S.CROSS_T1 - 2048) / max(n1, 1)))
    if n2 - n1 < S.CROSS_T2 - S.CROSS_T1 + 1024:
        w2 = int(w2 * 1.3) + 200
print(S.CROSS_T1, S.CROSS_T2)
