"""a1_real.py with the attention and verify kernels the stack serves, applied by the server's own functions.
--served v | v-mma | none; the other arguments are a1_real.py's."""
import os, sys
i = sys.argv.index("--served"); served = sys.argv[i + 1]; argv = sys.argv[1:i] + sys.argv[i + 2:]
if served != "none":
    os.environ.update(MLX_VLM_ATTENTION_POLICY="fused_v1", MLX_VLM_MTP_VERIFY_SCAN="joint_v1", MLX_VLM_TQ4_ATTENTION="m72_v1",
                      MLX_VLM_LAZY_PROMPT_EMBEDDINGS="1")
    if served == "v": os.environ["MLX_VLM_TQ4_EXACT_VERIFY_BELOW"] = "65536"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a1_real
import mlx.core as mx
from mlx_vlm.server import generation as g
hooks = []
def load(args):
    model, processor, drafter = a1_real.load_real(args)
    if served != "none":
        kv = dict(kv_bits=args.kv_bits, kv_quant_scheme=args.kv_quant_scheme)
        mode = g._resolve_tq4_mode_from_env(draft_kind="mtp", **kv)
        below = g._resolve_tq4_exact_verify_below_from_env(mode, draft_kind="mtp")
        g._apply_attention_policy_from_env(model)
        g._apply_mtp_verify_from_env(model, draft_kind="mtp", tq4_mode=mode, **kv)
        hooks.append(g._apply_tq4_attention_from_env(model, mode, draft_kind="mtp", exact_verify_below=below))
        g._apply_lazy_embeddings_from_env(model)
    return model, processor, drafter
code = a1_real.main(argv, load=load)
from mlx_vlm import tq4_fast
print("served", served, "peak GB", round(mx.get_peak_memory() / 1e9, 2), "routes", dict(getattr(tq4_fast, "route_counts", dict)() if callable(getattr(tq4_fast, "route_counts", None)) else {}))
sys.exit(code)
