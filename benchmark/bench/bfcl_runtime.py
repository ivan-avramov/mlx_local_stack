"""Interpreter and legacy shim paths for the developer-only BFCL environment."""

import os
import sys
from pathlib import Path

BENCHMARK = Path(__file__).resolve().parents[1]
BFCL_BIN = BENCHMARK.parent / ".venv-bfcl" / "bin"
LEGACY_SHIM = BENCHMARK / "bfcl_shim"


def use_bfcl_python(module):
    """Keep the existing python -m entry points usable from a serving or bench venv."""
    if Path(sys.prefix).resolve() == BFCL_BIN.parent.resolve():
        return
    python = BFCL_BIN / "python"
    if not os.access(python, os.X_OK):
        raise SystemExit("BFCL environment is missing. Run scripts/bootstrap_machine.sh first.")
    os.execv(python, [str(python), "-m", module, *sys.argv[1:]])
