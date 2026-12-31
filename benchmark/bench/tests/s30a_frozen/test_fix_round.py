"""S30-P3 fix round (spec v1.2): URL userinfo only for ssh-family schemes; scp-like needs a path character after `:`.
Class tags: [FIX] reproduces a failure the adopted findings fix (fails on candidate 1); [GAP] behaviour candidate 1 already has.
Hermetic: no router, worker, model, network or GPU."""
from __future__ import annotations

import json

import pytest

from bench import p426_harvest as H
from bench.tests import test_b2_s9_harvest as T9

OP = "op.erator@opcorp.io"
BS = chr(92)


def gate(tmp_path):
    return H.Gate(T9.scrub_for(tmp_path, (OP,)), {})


def kinds_of(tmp_path, data, dest="main"):
    return gate(tmp_path).check("f", data.encode() if isinstance(data, str) else data, dest)[1]


def review_of(tmp_path, data):
    g = gate(tmp_path)
    g.check("f", data.encode() if isinstance(data, str) else data, "evidence")
    return [e["address"] for e in g.review_emails()]


def put_main(w, **extra):
    p = w.root / "s1/rows.manifest.json"
    p.write_text(json.dumps(dict(json.loads(p.read_text()), **extra)))


# finding 1: non-ssh URL userinfo is an address
OTHER_SCHEME = ["https://git@gmail.com/x", "http://git@corp.io/", "ftp://git@host.io/", "HTTPS://git@gmail.com/x",
                "see https://git@gmail.com/x.", json.dumps("https://git@gmail.com/x")]
# finding 2: scp-like needs a path character after `:`
NO_PATH = ["git@gmail.com: thanks", "mail git@gmail.com:", "git@gmail.com:", 'git@gmail.com:"', "git@gmail.com:,", "git@gmail.com:\n",
           json.dumps("git@gmail.com: thanks"), json.dumps("git@gmail.com:")]
PERSONAL_NEW = OTHER_SCHEME + NO_PATH
# transport that must keep passing (controls and gap cases)
SSH_SCHEMES = ["ssh://git@gitlab.com/x/y.git", "SSH://git@gitlab.com/x/y.git", "git+ssh://git@host.io/r.git", "Git+SSH://git@host.io/r.git",
               "ssh+git://git@host.io/r.git", "ssh://GIT@GitHub.com/x/y.git", "ssh://git@host.io"]
PATH_CHARS = ["git@github.com:a/b.git", "git@github.com:~user/r", "git@github.com:/abs/r.git", "git@github.com:.hidden/r", "git@github.com:-x/r",
              "git@github.com:_x", "git@github.com:9/r"]
TRANSPORT_OK = SSH_SCHEMES + PATH_CHARS + ['{"c": "x' + BS + 'u0020git@github.com:a/b.git"}']


@pytest.mark.parametrize("text", PERSONAL_NEW)
def test_fix_non_transport_shape_in_main_file_refuses(tmp_path, text):                          # [FIX]
    assert "email" in kinds_of(tmp_path, text)


@pytest.mark.parametrize("text", PERSONAL_NEW)
def test_fix_non_transport_shape_in_evidence_file_is_listed(tmp_path, text):                    # [FIX]
    assert review_of(tmp_path, text), text


@pytest.mark.parametrize("text", PERSONAL_NEW)
def test_fix_non_transport_shape_next_to_a_transport_identity_still_refuses(tmp_path, text):    # [FIX]
    assert "email" in kinds_of(tmp_path, f"git clone git@github.com:exercism/cpp.git\n{text}")


@pytest.mark.parametrize("text", TRANSPORT_OK)
def test_inv_transport_shapes_stay_transport(tmp_path, text):                                    # [GAP]
    assert "email" not in kinds_of(tmp_path, text)
    assert review_of(tmp_path, text) == []


def test_fix_the_listed_address_is_the_bare_address(tmp_path):                                   # [FIX]
    assert review_of(tmp_path, "see https://git@gmail.com/x and git@gmail.com: thanks") == ["git@gmail.com"]


@pytest.mark.parametrize("text", ["https://git@opcorp.io/x", "git@opcorp.io: thanks", "git@opcorp.io:", "http://git@sub.opcorp.io/"])
@pytest.mark.parametrize("dest", ["main", "evidence"])
def test_inv_operator_domain_refuses_in_the_narrowed_shapes(tmp_path, text, dest):               # [GAP]
    assert H.OPERATOR_KIND in kinds_of(tmp_path, text, dest)


def test_gap_raw_json_u0020_boundary(tmp_path):                                                  # [GAP]
    raw = '{"c": "x' + BS + 'u0020git@github.com:a/b.git"}'
    assert "\\u0020" in raw and "email" not in kinds_of(tmp_path, raw) and review_of(tmp_path, raw) == []


def test_gap_raw_json_u0020_boundary_via_dumps(tmp_path):                                        # [GAP]
    raw = json.dumps({"c": "x git@github.com:a/b.git"}).replace("x ", "x" + BS + "u0020")
    assert "\\u0020" in raw and "email" not in kinds_of(tmp_path, raw)


def test_gap_backslash_parity_even_run_refuses(tmp_path):                                        # [GAP]
    raw = r'{"c": "x\\ngit@github.com:a/b.git"}'                 # escaped backslash, then the letters `ngit`: a local part `ngit`
    assert "\\\\ngit" in raw and "email" in kinds_of(tmp_path, raw)
    assert review_of(tmp_path, raw) == ["ngit@github.com"]


def test_gap_backslash_parity_odd_run_passes(tmp_path):                                          # [GAP]
    raw = r'{"c": "x\\\ngit@github.com:a/b.git"}'                # escaped backslash, then an `\n` escape: `git` after a newline
    assert "\\\\\\ngit" in raw and "email" not in kinds_of(tmp_path, raw)
    assert review_of(tmp_path, raw) == []


def test_gap_backslash_parity_through_real_serialization(tmp_path):                              # [GAP]
    passes = json.dumps({"c": "x\\\ngit@github.com:a/b.git"})        # value: backslash, newline, git@...
    refuses = json.dumps({"c": "x\\ngit@github.com:a/b.git"})        # value: backslash, `ngit@...`
    assert "email" not in kinds_of(tmp_path, passes)
    assert "email" in kinds_of(tmp_path, refuses)


def test_gap_uppercase_user_in_ssh_url(tmp_path):                                                # [GAP]
    assert review_of(tmp_path, "ssh://GIT@GitHub.com/x/y.git") == [] and "email" not in kinds_of(tmp_path, "ssh://GIT@GitHub.com/x/y.git")


def test_gap_non_utf8_evidence_file_transport_not_listed(tmp_path):                              # [GAP]
    data = b"\xff\xfe git clone git@github.com:exercism/cpp.git \x80 ssh://git@gitlab.com/x/y.git"
    assert review_of(tmp_path, data) == []


def test_gap_non_utf8_evidence_file_personal_still_listed(tmp_path):                             # [GAP]
    data = b"\xff\xfe git@github.com:exercism/cpp.git \x80 someone@gmail.com"
    assert review_of(tmp_path, data) == ["someone@gmail.com"]


def test_gap_non_utf8_main_file_personal_still_refuses(tmp_path):                                # [GAP]
    assert "email" in kinds_of(tmp_path, b"\xff git@github.com:x/y.git \x80 someone@gmail.com")


# ---------------------------------------------------------------- the harvest
@pytest.mark.parametrize("text", ["https://git@gmail.com/x", "http://git@corp.io/", "ftp://git@host.io/", "git@gmail.com: thanks",
                                  "git@gmail.com:"])
def test_fix_harvest_of_main_record_with_non_transport_shape_fails(tmp_path, text):             # [FIX]
    w = T9.World(tmp_path)
    put_main(w, contact=text)
    with pytest.raises(H.HarvestError, match=r"rows\.manifest\.json") as exc:
        w.harvest(emails=(OP,))
    assert "git@" not in str(exc.value)
    T9.nothing_published(w)


@pytest.mark.parametrize("text", ["ssh://GIT@GitHub.com/x/y.git", "git+ssh://git@host.io/r.git", "git@github.com:~u/r"])
def test_gap_harvest_of_main_record_with_ssh_shapes_is_valid(tmp_path, text):                    # [GAP]
    w = T9.World(tmp_path)
    put_main(w, contact=text)
    assert w.harvest(emails=(OP,))["state"] == "VALID"


def test_fix_harvest_evidence_file_with_https_userinfo_lists_it(tmp_path):                       # [FIX]
    w = T9.World(tmp_path)
    T9.put(w.root / "RUNLOG.md", "cloned https://git@gmail.com/x\n")
    assert w.harvest(emails=(OP,))["review"]["emails_count"] == 1


def test_gap_harvest_non_utf8_evidence_file_with_transport_has_empty_review(tmp_path):           # [GAP]
    w = T9.World(tmp_path)
    T9.put(w.root / "RUNLOG.md", b"\xff ran git clone git@github.com:exercism/cpp.git \x80\n")
    assert w.harvest(emails=(OP,))["review"]["emails_count"] == 0
