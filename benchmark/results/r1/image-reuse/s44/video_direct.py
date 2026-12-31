import sys
from mlx_vlm import load, generate
from mlx_vlm.prompt_utils import apply_chat_template
m, p = load(sys.argv[1]); v = sys.argv[2]
q = "What single colour fills this video? One word. If you see no video, say NONE."
t = apply_chat_template(p, m.config, [{"role": "user", "content": [{"type": "video"}, {"type": "text", "text": q}]}], video=[v], enable_thinking=False)
for label, kw in (("video passed    ", {"video": [v]}), ("video not passed", {})):
    r = generate(m, p, t, max_tokens=40, temperature=0.0, **kw); print(label, repr(r.text), r.prompt_tokens, flush=True)
