from pathlib import Path
p = Path("../C-served/tests/test_m87s3_check_served.py")
L = p.read_text().split("\n")
head, tail = L[:168], L[220:]          # lines 169..220 (1-based) are replaced
new = '''# ================================================================================ part C 1: hot against parked
def test_invariant_the_route_line_decides_hot_or_parked(tmp_path, inputs, monkeypatch):
    """[INVARIANT] replaces `test_defect_a_chat_in_a_hot_slot_counts_as_hot` (my F2 rule, ruled wrong by the designer: the
    row before C/t2 in capacity-hot2.json ends with hot_count 1, so C was parked). Settled rule: route `live` = hot,
    `apc` = parked. A row intended hot that the worker expanded (route `apc`, a restore window, no compact) is parked,
    stays in the table under its real way and is marked; it is never counted as intended."""
    rc, out, _ = T.run(tmp_path, inputs, monkeypatch, "switch", "apc", max_hot=2, park=("switch/S255/t2",))
    rec = T.load(out)
    x = next(r for r in rec["rows"] + rec["rejected"] if r["rid"] == "switch/S255/t2")
    assert rc == 0 and x["way"]["got"] == "parked" and x["way"]["as_intended"] is False
    assert "intended hot" in x["way"]["marks"][0]
    rows = {r["rid"]: r for r in rec["rows"]}
    assert rows["switch/S32/t2"]["way"]["got"] == "parked" and rows["switch/S32/t2"]["way"]["as_intended"]
'''.split("\n")
p.write_text("\n".join(head + new + tail))
