"""Grade two official BFCL items over a synthetic loopback HTTP endpoint."""

import json
import os
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

BENCHMARK = Path(__file__).resolve().parent
MODEL = "Ornith-1.0-35B-mlx-uniform-4bit"
ANSWERS = {
    "calculate_triangle_area": {"base": 10, "height": 5},
    "math_factorial": {"number": 5},
}


class Completion(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/v1/chat/completions"
        assert body["model"] == MODEL
        name = body["tools"][0]["function"]["name"]
        args = ANSWERS[name]
        self.server.seen.append(name)
        call = {"id": "fixture", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        message = {"role": "assistant", "content": None, "tool_calls": [call]}
        payload = json.dumps({
            "id": "fixture", "object": "chat.completion", "created": 1, "model": MODEL,
            "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 8, "total_tokens": 108},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def main():
    with tempfile.TemporaryDirectory(prefix=".bfcl-smoke-", dir=BENCHMARK.parent) as scratch:
        root = Path(scratch)
        env = {"HOME": scratch, "TMPDIR": scratch, "PATH": os.defpath,
               "PYTHONPATH": str(BENCHMARK), "HF_HUB_OFFLINE": "1",
               "PYTHON_DOTENV_DISABLED": "1", "MLX_BFCL_TIMEOUT_S": "10"}
        # The legacy path imports the shim in the real BFCL CLI subprocess.
        legacy = {**env, "PYTHONPATH": str(BENCHMARK / "bfcl_shim"),
                  "BFCL_PROJECT_ROOT": str(root / "legacy")}
        bfcl = Path(sys.executable).with_name("bfcl")
        for phase in ("generate", "evaluate"):
            proc = subprocess.run([str(bfcl), phase, "--help"], cwd=root, env=legacy,
                                  capture_output=True, text=True, timeout=60)
            assert proc.returncode == 0 and "registered local models" in proc.stderr, proc.stdout + proc.stderr

        with HTTPServer(("127.0.0.1", 0), Completion) as server:
            server.seen = []
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                # Launch from the general environment to exercise the normal native CLI handoff.
                bench_python = BENCHMARK.parent / ".venv-bench" / "bin" / "python"
                subprocess.run([
                    str(bench_python), "-m", "bench.run_bfcl_fc", "--host", "127.0.0.1",
                    "--port", str(server.server_port), "--model", MODEL, "--test-category", "simple_python",
                    "--limit", "2", "--out", str(root / "native"),
                ], cwd=root, env=env, timeout=120, check=True)
            finally:
                server.shutdown()
                worker.join()
            assert sorted(server.seen) == sorted(ANSWERS), server.seen

        result = json.loads((root / "native" / "bfcl.json").read_text())
        assert result["n"] == 2 and result["acc"] == 1 and result["skipped"] is False, result
        print("BFCL graded both loopback HTTP items correctly")


if __name__ == "__main__":
    main()
