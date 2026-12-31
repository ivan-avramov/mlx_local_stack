"""Interpreter and legacy shim paths for the developer-only BFCL environment."""

import os
import sys
from pathlib import Path

BENCHMARK = Path(__file__).resolve().parents[1]
BFCL_BIN = BENCHMARK.parent / ".venv-bfcl" / "bin"
LEGACY_SHIM = BENCHMARK / "bfcl_shim"
# The test modules that need the BFCL grader: the gate's `bfcl-pytest` step runs them in `.venv-bfcl`
# (`local_gate.BFCL_TESTS`, the same list), and every other interpreter leaves them out of collection.
TEST_MODULES = ("test_bfcl.py", "test_bfcl_failure_robustness.py", "test_bfcl_handler.py", "test_run_bfcl_guard.py")


def in_bfcl_python():
    return Path(sys.prefix).resolve() == BFCL_BIN.parent.resolve()


def use_bfcl_python(module):
    """Keep the existing python -m entry points usable from a serving or bench venv."""
    if in_bfcl_python():
        return
    python = BFCL_BIN / "python"
    if not os.access(python, os.X_OK):
        raise SystemExit("BFCL environment is missing. Run scripts/bootstrap_machine.sh first.")
    os.execv(python, [str(python), "-m", module, *sys.argv[1:]])
