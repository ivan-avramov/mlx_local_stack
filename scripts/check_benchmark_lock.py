"""Verify the installed benchmark runtime agrees with the Apple Silicon serving lock."""

from importlib.metadata import version
from pathlib import Path
import tomllib

from packaging.markers import Marker

RUNTIME_PINS = {
    "datasets", "huggingface-hub", "miniaudio", "mlx", "mlx-audio", "mlx-lm",
    "mlx-metal", "numpy", "opencv-python", "tokenizers", "transformers",
}
TARGET = {
    "python_full_version": "3.12.0",
    "python_version": "3.12",
    "platform_machine": "arm64",
    "sys_platform": "darwin",
    "platform_system": "Darwin",
    "os_name": "posix",
}


def main():
    repo = Path(__file__).resolve().parents[1]
    with (repo / "uv.lock").open("rb") as lock:
        packages = tomllib.load(lock)["package"]
    bench_pins = dict(line.split("==", 1) for line in
                      (repo / "benchmark/requirements-bench.lock").read_text().splitlines()
                      if line and not line.startswith(("#", "-")))
    problems = []
    for name in sorted(RUNTIME_PINS):
        serving = [p["version"] for p in packages if p["name"] == name and
                   (not p.get("resolution-markers") or
                    any(Marker(marker).evaluate(TARGET) for marker in p["resolution-markers"]))]
        bench = bench_pins.get(name)
        installed = version(name)
        if serving != [bench] or bench != installed:
            problems.append(f"{name}: uv.lock={serving}, bench lock={bench}, installed={installed}")
    if problems:
        raise SystemExit("\n".join(problems))
    print(f"{len(RUNTIME_PINS)} benchmark runtime pins match the Apple Silicon serving lock")


if __name__ == "__main__":
    main()
