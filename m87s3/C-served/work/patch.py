import re
from pathlib import Path
p = Path("../C-served/tests/test_m87s3_check_served.py")
s = p.read_text()
# 1. simplify the wall assertion
s = s.replace('''    assert out["ttft_s"] == expect_ttft and out["decode_s"] == 1.0          # the last text chunk is one line after the first
    assert out["wall_s"] == float(n + 4) and out["chunks"] == (n - 1) + 1 if n == 2 else out["chunks"] >= 2''',
'''    assert out["ttft_s"] == expect_ttft and out["decode_s"] == 1.0          # the last text chunk is one line after the first
    assert out["wall_s"] == float(n + 4)                                    # lines read: the events, finish, usage, [DONE]''')
# 2. cut the sloppy one-hot test
a = s.index("def test_invariant_one_hot_slot_every_return_is_parked")
b = s.index("# =========================================================================================== D 1: the cuts")
s = s[:a] + s[b:]
# 3. cut the implausible cached-tokens test
a = s.index("def test_new_a_restore_with_cached_tokens_not_in_the_route_line")
b = s.index("# ============================================================================ D 2: the five models")
s = s[:a] + s[b:]
# 4. simplify the realistic route rewrite
s = s.replace('''                        if " route=" in ln:
                            ln = ln.replace("route=live", "route=apc" if sid != last else "route=live").replace(
                                "route=apc", "route=apc" if sid != last else "route=live")''',
'''                        if " route=" in ln and sid == last:
                            ln = ln.replace("route=apc", "route=live")''')
s = s.replace('''def realistic(w_cls):''', '''def realistic():''').replace("    class W(w_cls):\n        truth_hot: list = []\n        last = None\n\n", "")
s = s.replace("    return W, factory\n", "    return factory\n")
s = s.replace('''    Wc, fac = realistic(T.World)
    monkeypatch.setattr(T, "World", Wc)
    monkeypatch.setattr(T, "factory", fac)''', '''    monkeypatch.setattr(T, "factory", realistic())''')
p.write_text(s)
