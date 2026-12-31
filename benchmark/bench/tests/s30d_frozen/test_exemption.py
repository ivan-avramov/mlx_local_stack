"""S30-P10 acceptance 2, 5, 6 (spec v1.1): which matches of a `main`-bound record are exempt, at EVERY `main`-bound scan site.

Classes: [FIX] reproduces the fixed failure; [INV] preserves an invariant (a refusal / a pass that stays); [NEW] new behaviour.
Every test drives the harvest's PUBLIC entry points (`bench.tests.s30d_frozen.s30d_support.SITES`), with the vector source committed at
HEAD of a temp git `main` checkout and records serialised as the harvest writes them (`json.dumps` bytes, escapes included).

ASSUMPTION: a refusal is a `HarvestError` whose text names `PII` and the class (`mDNS hostname`) once per refused match, and nothing is
published; an exempt match contributes no such entry."""
from __future__ import annotations

import json

import pytest

from bench.tests.s30d_frozen import s30d_support as S
from bench.tests.s30d_frozen.s30d_support import assert_published, assert_refused

SITES = pytest.mark.parametrize("site", S.SITES, ids=S.SITE_IDS)
TEXT = pytest.mark.parametrize("site", S.TEXT_SITES, ids=S.TEXT_SITE_IDS)


@pytest.fixture
def repo(tmp_path):
    return S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL, S.VEC, S.VEC2)))      # the vector, the control, a second vector


# ------------------------------------------------------------------------------------------------ acceptance 2: a file with only the vector
PASSING = {
    "only_the_vector": lambda: S.jdump(S.doc_with(S.VEC)),
    "real_shape_vector_and_control": lambda: S.jdump(S.doc_with(S.VEC, S.CTRL, "cat exercism.log", "ls ~/exercism")),
    "vector_as_key_and_value_and_field": lambda: S.jdump({"cmd": S.VEC, "lookup": {"local": {S.VEC: S.VEC}}}),
    "two_vectors": lambda: S.jdump(S.doc_with(S.VEC, S.VEC2)),
    "vector_inside_a_longer_command": lambda: S.jdump(S.doc_with("cd x && " + S.VEC + " | wc -l")),
    "vector_in_a_list": lambda: S.jdump({"commands": [S.VEC, S.CTRL, S.VEC]}),
}


@SITES
@pytest.mark.parametrize("case", sorted(PASSING))
def test_2_a_file_with_only_the_vector_publishes(tmp_path, repo, site, case):
    """[FIX] the stopped run: `positives.json`'s vector (`VEC`, the mDNS class) refused the publication (mDNS hostname). Baseline: refuses."""
    payload = PASSING[case]()
    assert_published(site, repo, site.run(tmp_path, repo, payload, "t1"), payload)


@SITES
def test_2_the_no_match_control_publishes(tmp_path, repo, site):
    """[INV] `-D<name>.local=true` has no word boundary before the name: no match today, none after."""
    payload = S.jdump(S.doc_with(S.CTRL))
    assert_published(site, repo, site.run(tmp_path, repo, payload, "t1"), payload)


@SITES
def test_2_the_vector_without_its_marked_source_still_refuses(tmp_path, site):
    """[INV] the exemption exists only through the committed, marked source line (the vector text itself is not special)."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.CTRL,)))
    assert_refused(site.run(tmp_path, repo, S.jdump(S.doc_with(S.VEC)), "t1"), mdns=1)


@TEXT
@pytest.mark.parametrize("shape", ["bare", "newline", "crlf", "prefix_lines", "tab_and_spaces"])
def test_2_raw_text_boundaries_of_a_vector_occurrence(tmp_path, repo, site, shape):
    """[FIX] raw (non-JSON) records: the vector alone in the file, at its start / end, after CRLF lines, between tabs."""
    payload = {"bare": S.VEC, "newline": S.VEC + "\n", "crlf": "first\r\n" + S.VEC + "\r\nlast\r\n",
               "prefix_lines": "x\n" * 20000 + S.VEC + "\n", "tab_and_spaces": "\t" + S.VEC + "\t \n"}[shape]
    r = site.run(tmp_path, repo, payload, "t1")
    assert r.ok, r.text


# ------------------------------------------------------------------------------------------------ acceptance 2: everything else refuses
REFUSING = {                     # id -> (payload, number of `mDNS hostname` refusals expected, extra text expected)
    "same_name_outside_the_vector": (S.jdump(S.doc_with(S.VEC, extra={"host": S.STRAY})), 1, ()),
    "same_name_after_the_vector": (S.jdump(S.doc_with(S.VEC, extra={"zhost": S.STRAY})), 1, ()),
    "same_name_on_the_vectors_own_line": (S.jdump({"lookup": {"local": {S.VEC: S.STRAY}}}), 1, ()),
    "subdomain_of_the_vector_name": (S.jdump(S.doc_with(S.VEC, extra={"host": "foo." + S.STRAY})), 1, ()),
    "a_different_local_name": (S.jdump(S.doc_with(S.VEC, extra={"host": S.mdns("my-laptop")})), 1, ()),
    "an_unmarked_vector_shaped_command": (S.jdump(S.doc_with(S.VEC, S.OTHER)), 1, ()),
    "a_host_chained_after_the_vector": (S.jdump(S.doc_with(S.VEC + "." + S.mdns("evil-host"))), 1, ()),
    "a_host_prefixing_the_vector_name": (S.jdump(S.doc_with(S.VEC, extra={"note": "ls " + S.mdns("my-exercism")})), 1, ()),
    "only_the_stray_name": (S.jdump({"host": S.STRAY}), 1, ()),
    "a_home_path": (S.jdump(S.doc_with(S.VEC, extra={"path": S.HOME_PATH})), 0, ("absolute home path",)),
    "a_linux_home_path": (S.jdump(S.doc_with(S.VEC, extra={"path": S.HOME_LINUX})), 0, ("absolute home path",)),
    "a_dash_flattened_home_path": (S.jdump(S.doc_with(S.VEC, extra={"path": S.HOME_DASH})), 0, ("dash-flattened",)),
    "an_hf_token": (S.jdump(S.doc_with(S.VEC, extra={"t": S.HF})), 0, ()),
    "an_api_key": (S.jdump(S.doc_with(S.VEC, extra={"t": S.SK})), 0, ()),
    "a_github_token": (S.jdump(S.doc_with(S.VEC, extra={"t": S.GHP})), 0, ()),
    "an_aws_key_id": (S.jdump(S.doc_with(S.VEC, extra={"t": S.AKIA})), 0, ()),
}


@SITES
@pytest.mark.parametrize("case", sorted(REFUSING))
def test_2_everything_but_the_vector_refuses_exactly_as_today(tmp_path, repo, site, case):
    """[NEW] (the vector's match is exempt; the one other match, or the other class, still refuses, once per match). Baseline:
    refuses too, with one more `mDNS hostname` entry (the vector's)."""
    payload, mdns, contains = REFUSING[case]
    assert_refused(site.run(tmp_path, repo, payload, "t1"), mdns=mdns, contains=contains)
    ok = S.jdump(S.doc_with(S.VEC))                                       # the same checkout does exempt the vector (the control)
    assert site.run(tmp_path, repo, ok, "t2").ok


@TEXT
def test_2_the_failure_path_of_the_spec_names_the_class(tmp_path, repo, site):
    """[NEW] the spec's failure path: the vector plus an added unmarked name (`OTHER`) refuses `PII: mDNS hostname`, once."""
    r = site.run(tmp_path, repo, S.VEC + "\n" + S.OTHER + "\n", "t1")
    assert_refused(r, mdns=1)
    assert "PII" in r.text


@TEXT
def test_2_two_matches_of_one_text_are_judged_by_position(tmp_path, repo, site):
    """[NEW] the same match text inside and outside an occurrence, in either order: exactly the outside one refuses."""
    for i, payload in enumerate((S.VEC + "\n" + S.STRAY + "\n", S.STRAY + "\n" + S.VEC + "\n", S.VEC + " " + S.STRAY + "\n")):
        assert_refused(site.run(tmp_path, repo, payload, f"t{i}"), mdns=1)


@TEXT
def test_2_several_stray_names_all_refuse(tmp_path, repo, site):
    """[NEW] no match is forgiven because another one in the file is exempt: vector + three stray names -> three refusals."""
    payload = "\n".join([S.VEC, S.STRAY, S.mdns("a-host"), S.VEC, S.mdns("b-host")]) + "\n"
    assert_refused(site.run(tmp_path, repo, payload, "t1"), mdns=3)


# ------------------------------------------------------------------------------------------------ acceptance 5: JSON escaping
QUOTED = 'echo "' + S.mdns("qhost") + '"'                     # value needs a `\"` in JSON
BACKSLASH = "dir C:\\" + S.mdns("bhost")                      # value `dir C:\bhost…` needs `\\` in JSON
BOTH = 'echo "C:\\' + S.mdns("both") + '" | tee'              # quote and backslash
UNICODE = "ls " + S.mdns("exercism") + " \u00fc"              # json.dumps (ensure_ascii) writes `\u00fc`


@pytest.fixture
def esc_repo(tmp_path):
    return S.make_repo(tmp_path, S.vectors_source(marked=(S.VEC, QUOTED, BACKSLASH, BOTH, UNICODE)))


@SITES
@pytest.mark.parametrize("vector", [QUOTED, BACKSLASH, BOTH], ids=["quote", "backslash", "quote_and_backslash"])
def test_5_a_vector_needing_json_escaping_is_exempt_in_its_escaped_occurrence(tmp_path, esc_repo, site, vector):
    """[NEW] the record holds the value as `json.dumps` writes it (`\\"`, `\\\\`); the literal's JSON-escaped form is an occurrence."""
    payload = S.jdump(S.doc_with(vector))
    assert vector.encode() not in payload and json.dumps(vector)[1:-1].encode() in payload      # the fixture really is escaped
    assert_published(site, esc_repo, site.run(tmp_path, esc_repo, payload, "t1"), payload)


@SITES
def test_5_non_ascii_vector_escaped_by_json_dumps(tmp_path, esc_repo, site):
    """[NEW] (interpretation: `json.dumps` defaults, `ensure_ascii`) the value written as `\\u00fc` is the escaped occurrence."""
    payload = S.jdump(S.doc_with(UNICODE))
    assert b"\\u00fc" in payload
    assert_published(site, esc_repo, site.run(tmp_path, esc_repo, payload, "t1"), payload)


@TEXT
@pytest.mark.parametrize("vector", [QUOTED, BACKSLASH, BOTH], ids=["quote", "backslash", "quote_and_backslash"])
def test_5_the_raw_occurrence_of_an_escaping_vector_is_exempt_too(tmp_path, esc_repo, site, vector):
    """[NEW] a non-JSON record (log text) carries the value raw."""
    r = site.run(tmp_path, esc_repo, f"ran: {vector}\n", "t1")
    assert r.ok, r.text


@SITES
@pytest.mark.parametrize("vector", [QUOTED, BACKSLASH, BOTH], ids=["quote", "backslash", "quote_and_backslash"])
def test_5_escaping_does_not_launder_a_stray_name(tmp_path, esc_repo, site, vector):
    """[NEW] the escaped vector is exempt; the bare name outside it in the same record still refuses (once)."""
    payload = S.jdump(S.doc_with(vector, extra={"host": S.mdns("qhost"), "h2": S.mdns("bhost"), "h3": S.mdns("both")}))
    assert_refused(site.run(tmp_path, esc_repo, payload, "t1"), mdns=3)


@SITES
def test_5_an_escaped_form_of_a_different_value_does_not_exempt(tmp_path, esc_repo, site):
    """[INV] an escaped `echo \\"<other>.local\\"` is no occurrence of a marked literal."""
    payload = S.jdump(S.doc_with('echo "' + S.mdns("zzhost") + '"'))
    assert b'\\"' in payload
    assert_refused(site.run(tmp_path, esc_repo, payload, "t1"), mdns=1)


@SITES
def test_5_an_escaping_vector_without_its_marked_line_refuses(tmp_path, site):
    """[INV] a quote / backslash vector in an UNMARKED line is no exemption."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.VEC,), unmarked=(QUOTED, BACKSLASH)))
    for i, v in enumerate((QUOTED, BACKSLASH)):
        assert_refused(site.run(tmp_path, repo, S.jdump(S.doc_with(v)), f"t{i}"), mdns=1)


# ------------------------------------------------------------------------------------------------ acceptance 6: other classes, same literal
CLASSES = {
    "home_path": (S.HOME_PATH, ("absolute home path",)),
    "linux_home": (S.HOME_LINUX, ("absolute home path",)),
    "dash_flattened": (S.HOME_DASH, ("dash-flattened",)),
    "hf_token": (S.HF, ()),
    "api_key": (S.SK, ()),
    "github_token": (S.GHP, ()),
    "aws_key_id": (S.AKIA, ()),
}


@SITES
@pytest.mark.parametrize("cls", sorted(CLASSES))
def test_6_a_non_mdns_match_inside_an_exempt_literal_still_refuses(tmp_path, site, cls):
    """[NEW] a marked literal that ALSO carries a path / token: its mDNS part is exempt, the other class refuses, and the mDNS class
    is not reported (the vector's own span is exempt). Baseline: refuses with the mDNS entry as well."""
    hostile = f"{S.VEC} {CLASSES[cls][0]}"
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.VEC, hostile)))
    r = site.run(tmp_path, repo, S.jdump(S.doc_with(hostile)), "t1")
    assert_refused(r, contains=CLASSES[cls][1])
    assert r.count("mDNS hostname") == 0, r.text
    assert CLASSES[cls][0] not in r.text                                  # a refusal never shows the match (it is published)


@SITES
def test_6_the_exempt_literal_does_not_exempt_a_path_outside_it(tmp_path, repo, site):
    """[INV] the home path next to (not inside) the vector refuses; same for a token."""
    for i, bad in enumerate((S.HOME_PATH, S.HF)):
        assert_refused(site.run(tmp_path, repo, S.jdump(S.doc_with(S.VEC, extra={"p": bad})), f"t{i}"))


@SITES
def test_6_a_marked_literal_that_is_only_a_secret_or_path_exempts_nothing(tmp_path, site):
    """[INV] only the mDNS class is exempt: a marked literal consisting of a token / home path leaves those matches refused."""
    repo = S.make_repo(tmp_path, S.vectors_source(marked=(S.VEC, S.HOME_PATH, S.HF)))
    for i, bad in enumerate((S.HOME_PATH, S.HF)):
        assert_refused(site.run(tmp_path, repo, S.jdump(S.doc_with(bad)), f"t{i}"), mdns=0)
