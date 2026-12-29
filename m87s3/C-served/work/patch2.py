from pathlib import Path
p = Path("../C-served/tests/test_m87s3_check_served.py")
s = p.read_text()
s = s.replace("REPO = Path.cwd()\n", "REPO = Path.cwd()\nORIG_FACTORY = T.factory\n", 1)
s = s.replace("        base = T.factory(w)\n", "        base = ORIG_FACTORY(w)\n")
p.write_text(s)
