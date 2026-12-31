"""One chat id; an earlier image is swapped for another of the same size. Does the answer follow the image?"""
import base64, json, struct, sys, urllib.request, zlib
MODEL = sys.argv[1]
def png(rgb, n=448):
    row = b"\0" + bytes(rgb) * n
    c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0)) + c(b"IDAT", zlib.compress(row * n)) + c(b"IEND", b"")).decode()
IMG = dict(red=png((220, 20, 20)), blue=png((20, 40, 220)))
def ask(chat, image, question, think=False):
    msgs = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": IMG[image]}}, {"type": "text", "text": "Here is a picture. Just reply: Noted."}]}]
    if question: msgs += [{"role": "assistant", "content": "Noted."}, {"role": "user", "content": question}]
    body = {"model": MODEL, "max_tokens": 2000 if think else 40, "temperature": 0.0, "enable_thinking": think, "messages": msgs}
    r = urllib.request.Request("http://127.0.0.1:8000/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "X-MLX-VLM-Chat-Id": chat})
    d = json.load(urllib.request.urlopen(r, timeout=600)); u = d["usage"]
    return (d["choices"][0]["message"]["content"] or "").strip()[:60], u["prompt_tokens"], (u.get("prompt_tokens_details") or {}).get("cached_tokens")

def chat(cid, image, turns, last):
    first = [{"type": "text", "text": "Here is a picture. Just reply: Noted."}]
    if image: first.insert(0, {"type": "image_url", "image_url": {"url": IMG[image]}})
    msgs = [{"role": "user", "content": first}]
    for q in turns: msgs += [{"role": "assistant", "content": "Noted."}, {"role": "user", "content": q}]
    if last: msgs += [{"role": "assistant", "content": "Noted."}, {"role": "user", "content": last}]
    body = {"model": MODEL, "max_tokens": 1500, "temperature": 0.0, "messages": msgs}
    r = urllib.request.Request("http://127.0.0.1:8000/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "X-MLX-VLM-Chat-Id": cid})
    d = json.load(urllib.request.urlopen(r, timeout=600)); u = d["usage"]
    return (d["choices"][0]["message"]["content"] or "").strip()[:50], u["prompt_tokens"], (u.get("prompt_tokens_details") or {}).get("cached_tokens")
T = ["Remember the number 17. Just reply: Noted.", "Remember the word lamp. Just reply: Noted.", "Remember the city Oslo. Just reply: Noted."]
Q1, Q2 = "What colour is the picture? One word.", "Name the main colour you see in the picture. Answer in one word."
print("deployed settings, thinking on; (answer, prompt tokens, reused tokens)")
for img, cid in (("red", "long"), (None, "text")):
    for n in range(4): print(img or "no image", "turn", n + 1, chat(cid, img, T[:n], None), flush=True)
    if img: print("red  turn 5, question 1", chat(cid, img, T, Q1), flush=True); print("BLUE turn 5, question 2", chat(cid, "blue", T, Q2), "<- same chat, image swapped", flush=True); print("BLUE turn 5, new chat   ", chat("ctl", "blue", T, Q2), "<- control", flush=True)
