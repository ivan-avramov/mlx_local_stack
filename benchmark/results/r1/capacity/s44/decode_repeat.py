"""C484: decode speed on a cached prompt. One prompt per context, then the identical request repeated in the same session
(same seed: identical tokens, identical work), so each repeat is one decode sample without a new prefill."""
import argparse, hashlib, json, sys, time
from bench import client, provenance
from bench.capacity_ladder import build_context
from bench.driver import MlxServeDriver
from bench.model_params import params_for
from bench.run_capacity import P475_CARRIER, P475_MAX_TOKENS, _calibrate

ap = argparse.ArgumentParser()
for a in ("--model", "--tag", "--out"): ap.add_argument(a, required=True)
ap.add_argument("--plan", default="16384:6,240000:12")
a = ap.parse_args()
state = provenance.assert_serving_state(a.model)
driver = MlxServeDriver(); driver.preload(a.model)
cpt, _ = _calibrate(driver, a.model)
provenance.assert_serving_state(a.model, expect=state)
params = {**params_for(a.model, profile="deployed"), "max_tokens": P475_MAX_TOKENS, "seed": 484}
with open(a.out, "x") as f:
    for part in a.plan.split(","):
        ctx, n = map(int, part.split(":"))
        body = {"model": a.model, "stream": False, **params, "messages": [
            {"role": "user", "content": build_context(ctx, cpt)[0] + "\n\n" + P475_CARRIER.read_text()}]}
        for i in range(n + 1):
            r = client._post("/v1/chat/completions", body, timeout=7200, headers={"x-session-id": f"c484c-{a.tag}-{ctx}"})
            t, m = r["timings"], r["choices"][0]["message"]
            text = (m.get("reasoning") or "") + "\x00" + (m.get("content") or "")
            row = dict(tag=a.tag, ctx=ctx, i=i, at=time.time(), prompt_tokens=r["usage"]["prompt_tokens"],
                       text_sha=hashlib.sha256(text.encode()).hexdigest()[:16], finish=r["choices"][0]["finish_reason"],
                       **{k: t.get(k) for k in ("cache_n", "prompt_n", "prompt_ms", "predicted_n", "predicted_ms",
                                                "predicted_per_second", "draft_rounds", "draft_n", "draft_n_accepted", "peak_memory")})
            f.write(json.dumps(row) + "\n"); f.flush(); print(row, flush=True)
            if i and not (row["cache_n"] or 0) > 0.9 * row["prompt_tokens"]:
                sys.exit(f"STOP: repeat {i} at {ctx} was not served from the session cache")
