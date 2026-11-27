"""Actual runtime inputs for replaying published benchmark results."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from bench.tests.p371_baseline.new_side import FROZEN_BENCH_LOCK, TOOLCHAIN_LOCK_NEW

ROOT = Path(__file__).resolve().parents[3]


def archived_lock(path=FROZEN_BENCH_LOCK, expected=TOOLCHAIN_LOCK_NEW):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"historical benchmark lock digest mismatch: {path}")
    return path


def python():
    executable = ROOT / ".venv-p371/bin/python"
    if not executable.is_file():
        raise RuntimeError("Missing historical runtime. Run scripts/bootstrap_machine.sh.")
    pins = dict(line.split("==", 1) for line in archived_lock().read_text().splitlines() if "==" in line)
    expected = ["3.12.15", pins["numpy"], pins["scipy"]]
    probe = "import json, platform, numpy, scipy; print(json.dumps([platform.python_version(), numpy.__version__, scipy.__version__]))"
    observed = json.loads(subprocess.check_output([str(executable), "-I", "-c", probe], text=True))
    if observed != expected:
        raise RuntimeError(f"historical Python/NumPy/SciPy versions {observed} differ from {expected}")
    return str(executable)
