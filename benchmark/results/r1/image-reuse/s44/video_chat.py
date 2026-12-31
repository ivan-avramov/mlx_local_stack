"""Does a video reach the model on the cached chat route? Same request with and without a chat id."""
import base64, json, sys, urllib.request
MODEL = sys.argv[1]
V = "data:video/mp4;base64," + base64.b64encode(open(__file__.replace("video_chat.py", "red.mp4"), "rb").read()).decode()
def ask(chat):
    body = {"model": MODEL, "max_tokens": 40, "temperature": 0.0, "enable_thinking": False, "messages": [{"role": "user", "content": [
        {"type": "video_url", "video_url": {"url": V}}, {"type": "text", "text": "What single colour fills this video? One word. If you see no video, say NONE."}]}]}
    h = {"Content-Type": "application/json", **({"X-MLX-VLM-Chat-Id": chat} if chat else {})}
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8000/v1/chat/completions", json.dumps(body).encode(), h), timeout=600))
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300]
    return d["choices"][0]["message"]["content"], d["usage"]
print("no chat id ", ask(None), flush=True)
print("with chat id", ask("video-1"), flush=True)
