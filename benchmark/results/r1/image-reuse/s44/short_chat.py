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
Q1, Q2 = "What colour is the picture? One word.", "Name the main colour you see in the picture. Answer in one word."
for think in (False, True):
    t = f"think={think}"; c = f"swap-{think}"
    print(t, "1 red, first turn      ", ask(c, "red", None, think), flush=True)
    print(t, "2 red, question 1      ", ask(c, "red", Q1, think), flush=True)
    print(t, "3 BLUE, question 2     ", ask(c, "blue", Q2, think), " <- same chat, image swapped", flush=True)
    print(t, "4 BLUE, question 2, new", ask(c + "-fresh", "blue", Q2, think), " <- control", flush=True)
    c2 = c + "-same"
    print(t, "5 blue then blue       ", ask(c2, "blue", Q1, think), ask(c2, "blue", Q2, think), " <- known positive for reuse", flush=True)
