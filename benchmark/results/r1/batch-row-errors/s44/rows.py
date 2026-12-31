"""One chat's grammar fails in a shared batch of a real model (C492): do the others go on?"""
import sys, threading, time
import mlx_vlm
from mlx_vlm.server.generation import ResponseGenerator, GenerationArguments as Args
from mlx_vlm.structured import build_json_schema_logits_processor as schema_processor

print("code:", mlx_vlm.__file__.split("/")[-3], flush=True)
gen = ResponseGenerator(sys.argv[1])
gen.wait_until_ready()
fused = []
hook = type(gen.model.language_model).fused_greedy_decode
def counted(self, inputs, cache=None, logits_processors=None, **kw):
    out = hook(self, inputs, cache=cache, logits_processors=logits_processors, **kw)
    if logits_processors and out is not None: fused.append(inputs.shape[0])
    return out
type(gen.model.language_model).fused_greedy_decode = counted
SCHEMA = {"type": "object", "properties": {"name": {"type": "string"}, "story": {"type": "string"}, "year": {"type": "integer"}},
          "required": ["name", "story", "year"], "additionalProperties": False}
TOPICS = ["a lighthouse keeper", "a clock maker", "a river pilot"]
def prompt(i):
    text = f"Give a JSON object with name, story (three sentences) and year about {TOPICS[i]}."
    return gen.tokenizer.apply_chat_template([{"role": "user", "content": text}], tokenize=False, add_generation_prompt=True, enable_thinking=False)
def processor(fail_at=None):
    made = schema_processor(gen.tokenizer, SCHEMA)
    if fail_at:
        consume, calls = made._consume_tokens, []
        def broken(tokens):
            calls.append(1)
            # A token the grammar cannot accept here: the real matcher then reports its own error.
            consume([gen.tokenizer.encode("}}}}")[0]] if len(calls) >= fail_at else tokens)
        made._consume_tokens = broken
    return [made]
def run(jobs):
    out, threads = {}, []
    def go(i, args):
        text, error, n = "", None, 0
        try:
            _, tokens = gen.generate(prompt(i), args=args)
            for t in tokens: text += t.text; n += t.token_count or 0
        except Exception as e: error = f"{type(e).__name__}: {str(e)[:90]}"
        out[i] = (text, n, error)
    for i, args in jobs.items():
        threads.append(threading.Thread(target=go, args=(i, args))); threads[-1].start()
    for t in threads: t.join()
    return out
def make(kind, fail_at=None, i=0, grammar=True):
    base = dict(max_tokens=220, enable_thinking=False, logits_processors=processor(fail_at) if grammar else None)
    return Args(**base, temperature=0.0) if kind == "greedy" else Args(**base, temperature=0.8, seed=40 + i, typical_p=0.9)
import json, hashlib
def ok(r):
    try: return r[2] is None and sorted(json.loads(r[0])) == ["name", "story", "year"]
    except Exception: return False
def shared(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y: break
        n += 1
    return f"{n}/{len(b)}"
for kind in ("greedy", "sampled, typical_p"):
    alone = {i: run({i: make(kind, i=i)})[i] for i in range(3)}
    fused.clear(); t = time.time()
    together = run({i: make(kind, i=i) for i in range(3)}); wall = time.time() - t
    print(f"[{kind}] all healthy: same as alone {[together[i] == alone[i] for i in range(3)]} tokens {[alone[i][1] for i in range(3)]} wall {wall:.1f}s fused steps {len(fused)} rows max {max(fused, default=0)}", flush=True)
    print("   valid JSON alone", [ok(alone[i]) for i in range(3)], "together", [ok(together[i]) for i in range(3)], "digest alone", [hashlib.sha1(alone[i][0].encode()).hexdigest()[:6] for i in range(3)], "together", [hashlib.sha1(together[i][0].encode()).hexdigest()[:6] for i in range(3)], "equal start", [shared(together[i][0], alone[i][0]) for i in range(3)], flush=True)
    again = run({i: make(kind, i=i) for i in range(3)})
    print("   together, repeated: same", [again[i] == together[i] for i in range(3)], flush=True)
    for at in (1, 12):
        fused.clear()
        got = run({0: make(kind, i=0), 1: make(kind, at, i=1), 2: make(kind, i=2)})
        print(f"[{kind}] chat 1 fails at {at}: chats 0, 2 same as alone {[got[i] == alone[i] for i in (0, 2)]} errors {[got[i][2] for i in range(3)]} chat 1 tokens {got[1][1]} valid start {alone[1][0].startswith(got[1][0])} fused rows max {max(fused, default=0)}", flush=True)
        print("   valid JSON", [ok(got[i]) for i in (0, 2)], "equal to healthy together", [got[i] == together[i] for i in (0, 2)], "equal start", [shared(got[i][0], together[i][0]) for i in (0, 2)], flush=True)
a = [run({0: make("sampled", i=0, grammar=False)})[0] for _ in range(2)]
print("typical_p with a seed, repeated alone: same", a[0] == a[1], flush=True)
gen.stop_and_join() if hasattr(gen, "stop_and_join") else setattr(gen, "_stop", True)
