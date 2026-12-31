"""The chat route with a clip: read it, go on in text, then swap the clip for one of the same size."""
import base64, json, os, sys, time, urllib.request
MODEL, D = sys.argv[1], sys.argv[2]
def clip(name): return "data:video/mp4;base64," + base64.b64encode(open(os.path.join(D, name + ".mp4"), "rb").read()).decode()
Q = "What single colour fills this video? One word. If you see no video, say NONE."
def user(colour): return {"role": "user", "content": [{"type": "video_url", "video_url": {"url": clip(colour)}}, {"type": "text", "text": Q}]}
def ask(label, chat, messages):
    body = {"model": MODEL, "max_tokens": 40, "temperature": 0.0, "enable_thinking": False, "messages": messages}
    h = {"Content-Type": "application/json", **({"X-MLX-VLM-Chat-Id": chat} if chat else {})}
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8000/v1/chat/completions", json.dumps(body).encode(), h), timeout=900))
    except urllib.error.HTTPError as e:
        print(label, e.code, e.read()[:300], flush=True); return ""
    text, u = d["choices"][0]["message"]["content"], d["usage"]
    print(f"{label:34} {text!r:22} prompt {u.get('prompt_tokens', u.get('input_tokens'))} cached {(u.get('prompt_tokens_details') or {}).get('cached_tokens')}", flush=True)
    return text
c = f"clip-{time.time()}"
ask("red clip, no chat id", None, [user("red")])
a = ask("red clip, chat", c, [user("red")])
again = {"role": "user", "content": "Look at the video again. " + Q}
def chat(colour, first): return [user(colour), {"role": "assistant", "content": first}, again]
ask("same chat goes on in text", c, chat("red", a))
c = f"swap-{time.time()}"
ask("red clip, second chat", c, chat("red", "Noted."))
ask("same chat, clip swapped for blue", c, chat("blue", "Noted."))
ask("the same, no chat id (control)", None, chat("blue", "Noted."))
ask("blue clip, then a red one added", c, [*chat("blue", "Noted."), {"role": "assistant", "content": "Blue"}, {"role": "user", "content": [{"type": "video_url", "video_url": {"url": clip("red")}}, {"type": "text", "text": "And this new video? One word."}]}])
