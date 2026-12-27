"""Diagnostic (never a part B record): the 16K cold cell alone, through the part B tool."""
import sys
sys.path.insert(0, sys.argv.pop(1))
from bench import m87_s3_speed as S
S.CELLS = ("cold16k",)
raise SystemExit(S.main(sys.argv[1:]))
