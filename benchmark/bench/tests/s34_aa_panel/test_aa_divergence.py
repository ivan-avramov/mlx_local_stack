"""S34-P5 W1 — the pre-judging divergence diagnostics (`divergence.json`, written by `export`; AC4 second half).

Hand-computed on one fixture pair (item `alpha`):
    ref  final file  "one two three four\\n"            tokens 4
    test final file  "one two TEST four five\\n"        tokens 5
    token edit distance: over the judged DIFF text (spec v1.2), see the test; 2 edits of 33 tokens
    diff = `p426_panel._udiff` of the start stub; |log(len_test / len_ref)|; total diff size = len_ref + len_test
    tools: ref edit×1, test edit×1 + bash×2 → difference 2
Contract C4 of `aa_world` (key names by regex, definitions as above); a reading the designer changes edits C4 once.
"""

import json
import math
import re

import pytest

from bench import p426_panel as P
from bench.tests.s34_aa_panel import aa_world as W

REF_SRC, TEST_SRC = "one two three four\n", "one two TEST four five\n"
START = "# stub\n"


@pytest.fixture(scope="module")
def divergence(tmp_path_factory):
    w = W.build_world(tmp_path_factory.mktemp("div"), items=[
        W.item("alpha", REF_SRC, TEST_SRC, ref_tools=("edit",), test_tools=("edit", "bash", "bash")),
        W.item("same", "x y\n", "x y\n")])
    r = W.export(w)
    assert r.returncode == 0, r.stderr
    return json.loads((w.out / W.MEMBER / "divergence.json").read_text())


def _val(rec, pattern):
    hits = W.dig(rec, pattern)
    assert hits, f"no field matching {pattern!r} in {rec}"
    return [v for _, v in hits if isinstance(v, (int, float))]


def test_divergence_json_has_a_record_for_the_judged_pair_only(divergence):
    """[new] AC4: a record for the judged item; the identical pair (never judged) has none."""
    assert W.item_record(divergence, "alpha") is not None
    assert W.item_record(divergence, "same") is None


def _diffs():
    """The two judged diff texts (`_udiff` takes bytes)."""
    return (P._udiff("alpha.py", START.encode(), REF_SRC.encode()), P._udiff("alpha.py", START.encode(), TEST_SRC.encode()))


def _tokens(text):
    """Spec v1.2: word runs and single symbols of the judged diff text (what the judges see)."""
    return re.findall(r"\w+|[^\w\s]", text)


def _levenshtein(a, b):
    """An independent oracle (plain DP)."""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def test_token_edit_distance_is_normalised_levenshtein_of_the_judged_diff_text(divergence):
    """[new] AC4 (spec v1.2: tokens = word runs and single symbols of the judged diff text). Hand count of the two diffs
    (`--- a/alpha.py`, `+++ b/alpha.py`, `@@ -1 +1 @@` 8 tokens each, `-# stub` 3, then `+one two three four` 5 vs
    `+one two TEST four five` 6): 32 and 33 tokens, 2 edits → 2 / 33; the independent DP oracle agrees."""
    dr, dt = _diffs()
    tr, tt = _tokens(dr), _tokens(dt)
    assert (len(tr), len(tt)) == (32, 33), "the hand count of the fixture diffs is off (a fixture bug, not the candidate)"
    want = _levenshtein(tr, tt) / max(len(tr), len(tt))
    assert want == pytest.approx(2 / 33)
    assert any(v == pytest.approx(want) for v in _val(W.item_record(divergence, "alpha"), r"edit|token"))


def test_abs_log_diff_length_ratio_uses_the_packet_length_definition(divergence):
    """[new] AC4: |log(len(diff_test)/len(diff_ref))| with the diff of `p426_panel._udiff` (the packet length definition)."""
    lr, lt = map(len, _diffs())
    assert lr != lt
    assert any(v == pytest.approx(abs(math.log(lt / lr)), abs=1e-9) for v in _val(W.item_record(divergence, "alpha"), r"log|ratio"))


def test_total_diff_size_is_the_sum_of_both_diff_lengths(divergence):
    """[new] AC4: total diff size = len(ref diff) + len(test diff) characters (reading C4)."""
    lr, lt = map(len, _diffs())
    assert any(v == lr + lt for v in _val(W.item_record(divergence, "alpha"), r"size|total"))


def test_tool_count_difference_is_the_absolute_difference_of_totals(divergence):
    """[new] AC4: |3 − 1| = 2."""
    assert any(v == 2 for v in _val(W.item_record(divergence, "alpha"), r"tool"))


def test_divergence_is_written_before_any_judge_ran(tmp_path):
    """[new] Spec 'before any judge runs (part of the export)': no verdict file exists when divergence.json does."""
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    m = w.out / W.MEMBER
    assert (m / "divergence.json").is_file() and not list(m.rglob("*.verdict.json"))
