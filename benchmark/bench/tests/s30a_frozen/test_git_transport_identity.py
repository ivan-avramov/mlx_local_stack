"""S30-P3: a git transport identity is not an address; personal addresses and operator addresses behave as before.
Class tags: [FIX] reproduces a failure the spec fixes; [INV] preserves an invariant; [NEW] exercises new behaviour.
Hermetic: no router, worker, model, network or GPU."""
from __future__ import annotations

import json

import pytest

from bench import p426_harvest as H
from bench.tests import test_b2_s9_harvest as T9

OP = "op.erator@opcorp.io"            # not RFC 2606 reserved
OPERATOR_KIND = H.OPERATOR_KIND


def gate(tmp_path, emails=(OP,)):
    return H.Gate(T9.scrub_for(tmp_path, emails), {})


def kinds_of(tmp_path, data, dest="main", emails=(OP,)):
    if isinstance(data, str):
        data = data.encode()
    return gate(tmp_path, emails).check("f", data, dest)[1]


def review_of(tmp_path, data, emails=(OP,)):
    g = gate(tmp_path, emails)
    g.check("f", data.encode() if isinstance(data, str) else data, "evidence")
    return [e["address"] for e in g.review_emails()]


def put_main(w, **extra):
    p = w.root / "s1/rows.manifest.json"
    p.write_text(json.dumps(dict(json.loads(p.read_text()), **extra)))


TRANSPORT_TEXT = [
    "git clone git@github.com:exercism/cpp.git",
    "ssh://git@gitlab.com/x/y.git",
    "git+ssh://git@host.io/r.git",
    "GIT@GitHub.com:x/y",
    "git@github.com:x/y.git",
    "start: git@github.com:x/y",
]
# raw serialized JSON, escapes included
TRANSPORT_JSON = [json.dumps(s) for s in (
    "git clone git@bitbucket.org:team/repo.git",
    "a\ngit clone git@github.com:x/y.git",
    "a\tgit clone git@github.com:x/y.git",
    "a\rgit clone git@github.com:x/y.git",
    "a git clone git@github.com:x/y.git",
    "a\u0001git@github.com:x/y.git",
    'nested "git@github.com:x/y.git"',
)] + [r'{"c": "x\\git@github.com:a/b.git"}', r'{"c": "x\/git@github.com:a/b.git"}', r'{"c": "x\bgit@github.com:a/b.git"}',
      r'{"c": "x\fgit@github.com:a/b.git"}', r'{"c": "x git@github.com:a/b.git"}', r'{"c": "x\"git@github.com:a/b.git"}']
TRANSPORT = TRANSPORT_TEXT + TRANSPORT_JSON

PERSONAL = [
    "someone@gmail.com", json.dumps("git@gmail.com"), "git@corp.io.", "git@corp.io,", "git@corp.io", "foo.git@gmail.com:x",
    "alice+git@corp.io:x", "gitter@corp.io:x", "git.alice@corp.io", "xgit@corp.io:x", "tgit@corp.io", "deploy@corp.io:r.git",
    "hg@corp.io:r", "x git@gmail.com now", "see git@gmail.com.", 'git@gmail.com"',
]


# ---------------------------------------------------------------- criterion 1 (Gate, main)
@pytest.mark.parametrize("text", TRANSPORT)
def test_fix_transport_identity_in_main_file_is_not_an_email_refusal(tmp_path, text):          # [FIX]
    assert "email" not in kinds_of(tmp_path, text)


def test_fix_transport_literal_passes_with_data_unchanged_and_no_kinds(tmp_path):              # [FIX]
    data = b"git clone git@github.com:exercism/cpp.git"
    out, kinds = gate(tmp_path).check("f", data, "main")
    assert kinds == [] and out == data


def test_fix_transport_identity_in_non_utf8_main_file(tmp_path):                               # [FIX]
    data = b"\xff\xfe git clone git@github.com:exercism/cpp.git \x80"
    assert "email" not in kinds_of(tmp_path, data)


def test_fix_transport_identity_in_long_line_main_file(tmp_path):                              # [FIX]
    data = "x " * 50000 + "git clone git@github.com:exercism/cpp.git " + "y " * 50000
    assert "email" not in kinds_of(tmp_path, data)


def test_fix_two_transport_identities_in_one_file(tmp_path):                                   # [FIX]
    assert "email" not in kinds_of(tmp_path, "git@github.com:a/b.git ssh://git@gitlab.com/x/y.git")


# ---------------------------------------------------------------- criterion 2 (Gate, main)
@pytest.mark.parametrize("text", PERSONAL)
def test_inv_personal_address_in_main_file_refuses(tmp_path, text):                            # [INV]
    assert "email" in kinds_of(tmp_path, text)


def test_inv_personal_address_refusal_does_not_echo_it(tmp_path):                              # [INV]
    _, kinds = gate(tmp_path).check("f", b"someone@gmail.com", "main")
    assert "email" in kinds and all("someone" not in k for k in kinds)


# ---------------------------------------------------------------- criterion 3
@pytest.mark.parametrize("t", TRANSPORT)
def test_inv_transport_plus_personal_address_still_refuses_in_main(tmp_path, t):               # [INV]
    assert "email" in kinds_of(tmp_path, f"{t}\n someone@gmail.com")


def test_inv_personal_address_before_transport_refuses(tmp_path):                              # [INV]
    assert "email" in kinds_of(tmp_path, "someone@gmail.com git@github.com:x/y.git")


def test_inv_bare_git_address_next_to_transport_still_refuses(tmp_path):                       # [INV]
    assert "email" in kinds_of(tmp_path, "git@github.com:x/y.git and git@gmail.com")
    assert "email" in kinds_of(tmp_path, "git@gmail.com and git@github.com:x/y.git")


def test_inv_same_host_transport_and_bare_address_in_one_file(tmp_path):                       # [INV]
    assert "email" in kinds_of(tmp_path, "git@github.com:x/y.git then mail git@github.com now")


def test_fix_evidence_lists_only_the_personal_address(tmp_path):  # [FIX]
    assert review_of(tmp_path, "git@github.com:x/y.git maintainer@corp-mail.example.co") == ["maintainer@corp-mail.example.co"]


# ---------------------------------------------------------------- criterion 4 (operator)
OP_CASES = ["git@opcorp.io:r.git", "git@sub.opcorp.io:r.git", "ssh://git@opcorp.io/r.git", "GIT@OpCorp.io:r.git",
            "git+ssh://git@opcorp.io/r.git", json.dumps("a\ngit clone git@opcorp.io:r.git"), OP]


@pytest.mark.parametrize("text", OP_CASES)
@pytest.mark.parametrize("dest", ["main", "evidence"])
def test_inv_operator_identity_refuses_everywhere(tmp_path, text, dest):                       # [INV] (transport shapes guard the fix)
    assert OPERATOR_KIND in kinds_of(tmp_path, text, dest)


@pytest.mark.parametrize("text", ["alice@opcorp.io", "git@opcorp.io", "gitter@sub.opcorp.io:x"])
def test_inv_any_operator_local_part_refuses(tmp_path, text):                                  # [INV]
    assert OPERATOR_KIND in kinds_of(tmp_path, text)


def test_inv_operator_transport_with_non_operator_transport_still_refuses(tmp_path):           # [INV]
    assert OPERATOR_KIND in kinds_of(tmp_path, "git@github.com:a/b.git git@opcorp.io:r.git")


def test_inv_foreign_transport_host_is_not_operator(tmp_path):                                 # [INV]
    assert OPERATOR_KIND not in kinds_of(tmp_path, "git@github.com:a/b.git")


def test_inv_operator_transport_never_enters_review_list(tmp_path):                            # [INV]
    assert review_of(tmp_path, "git@opcorp.io:r.git") == []


# ---------------------------------------------------------------- criterion 5 (review list)
@pytest.mark.parametrize("text", TRANSPORT)
def test_fix_transport_identity_not_in_review_list(tmp_path, text):                            # [FIX]
    assert review_of(tmp_path, text) == []


@pytest.mark.parametrize("text", PERSONAL)
def test_inv_personal_address_is_in_review_list(tmp_path, text):                               # [INV]
    assert review_of(tmp_path, text), text


def test_fix_review_list_format_and_sources_with_transport_present(tmp_path):                  # [FIX]
    g = gate(tmp_path)
    g.check("a.md", b"x@corp.io", "evidence")
    g.check("b.md", b"x@corp.io git@github.com:a/b.git", "evidence")
    assert g.review_emails() == [dict(address="x@corp.io", sources=["a.md", "b.md"])]


def test_inv_review_list_format_and_sources_unchanged(tmp_path):                               # [INV]
    g = gate(tmp_path)
    g.check("a.md", b"x@corp.io", "evidence")
    g.check("b.md", b"x@corp.io y@corp.io", "evidence")
    assert g.review_emails() == [dict(address="x@corp.io", sources=["a.md", "b.md"]), dict(address="y@corp.io", sources=["b.md"])]


def test_fix_transport_only_sources_do_not_create_review_entry(tmp_path):                      # [FIX]
    g = gate(tmp_path)
    g.check("a.md", b"git@github.com:a/b.git", "evidence")
    g.check("b.md", b"ssh://git@gitlab.com/x/y.git", "evidence")
    assert g.review_emails() == []


def test_inv_evidence_file_never_refuses_for_foreign_addresses(tmp_path):                      # [INV]
    assert "email" not in kinds_of(tmp_path, "someone@gmail.com", "evidence")


def test_inv_reserved_names_stay_allowed_in_main(tmp_path):                                    # [INV]
    assert "email" not in kinds_of(tmp_path, "x@example.com")


def test_inv_default_dest_lists_personal_address(tmp_path):                                     # [INV]
    g = gate(tmp_path)
    g.check("f", b"someone@gmail.com")
    assert [e["address"] for e in g.review_emails()] == ["someone@gmail.com"]


# ---------------------------------------------------------------- whole harvest
HARVEST_TEXTS = TRANSPORT_TEXT[:4] + [json.loads(j) for j in TRANSPORT_JSON[:5]]


@pytest.mark.parametrize("text", HARVEST_TEXTS)
def test_fix_harvest_of_main_record_with_transport_identity_is_valid(tmp_path, text):          # [FIX]
    w = T9.World(tmp_path)
    put_main(w, contact=text)
    assert w.harvest(emails=(OP,))["state"] == "VALID"


@pytest.mark.parametrize("address", ["someone@gmail.com", "git@gmail.com", "gitter@corp.io:x", "foo.git@gmail.com:x"])
def test_inv_harvest_of_main_record_with_personal_address_fails(tmp_path, address):            # [INV]
    w = T9.World(tmp_path)
    put_main(w, contact=address)
    with pytest.raises(H.HarvestError, match=r"rows\.manifest\.json") as exc:
        w.harvest(emails=(OP,))
    assert address not in str(exc.value)
    T9.nothing_published(w)


def test_inv_harvest_with_transport_and_personal_address_fails(tmp_path):                      # [INV]
    w = T9.World(tmp_path)
    put_main(w, contact="git clone git@github.com:x/y.git", other="someone@gmail.com")
    with pytest.raises(H.HarvestError, match=r"rows\.manifest\.json"):
        w.harvest(emails=(OP,))
    T9.nothing_published(w)


@pytest.mark.parametrize("text", ["git@opcorp.io:r.git", "ssh://git@sub.opcorp.io/r.git"])
def test_inv_harvest_with_operator_transport_fails(tmp_path, text):                            # [INV]
    w = T9.World(tmp_path)
    put_main(w, contact=text)
    with pytest.raises(H.HarvestError):
        w.harvest(emails=(OP,))
    T9.nothing_published(w)


def test_fix_harvest_evidence_file_with_transport_has_empty_review(tmp_path):                  # [FIX]
    w = T9.World(tmp_path)
    T9.put(w.root / "RUNLOG.md", "ran git clone git@github.com:exercism/cpp.git\n")
    doc = w.harvest(emails=(OP,))
    assert doc["review"]["emails_count"] == 0 and T9.entry(doc, "leg:RUNLOG.md")["destination"] == "evidence"


def test_fix_harvest_evidence_file_with_transport_and_personal_lists_one(tmp_path):  # [FIX]
    w = T9.World(tmp_path)
    T9.put(w.root / "RUNLOG.md", "git@github.com:x/y.git maintainer@corp-mail.example.co\n")
    assert w.harvest(emails=(OP,))["review"]["emails_count"] == 1
