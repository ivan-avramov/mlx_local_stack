"""S32-P5 acceptance 9 (constraint 12): publication hygiene — (a) the box username / a configured hostname in escaped text and after a
separator never survives the harvest, and a residual one the scrub cannot remove refuses for `main` and is a review item for
`evidence`; (b) the probe's sandbox HOME is published as `$PROBE_HOME` and passes the PII check; (c) `bench.host_env` records
`/usr/local/bin` as `{count, sha256}`, never the names, and `diff()` names the directory and the counts, never an entry.

Every case runs for the stage-3 / P426 harvest (`lever mtp`, `wave2`) — "for every identity (stage 3 included)" — through the public
`harvest_wave2` (RUNLOG.md is an evidence file; `leg.json` a main one) and `_publish`. All names, hosts and paths are fakes.
[FIX] fails on the baseline by design; [INV] passes there."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from bench import host_env as he
from bench import p426_harvest as H
from bench.tests import b2_frozen_support as BS
from bench.tests.s32_part2 import support as T

USER, HOST = "s32user", "s32box"
TOKEN = {USER: re.compile(rf"(?<![A-Za-z0-9]){USER}(?![A-Za-z0-9])"), HOST: re.compile(rf"(?<![A-Za-z0-9]){HOST}(?![A-Za-z0-9])")}


ESC = re.compile(r"\\+(?:[ntrbf/\"\\]|u[0-9a-fA-F]{4})")


def has_token(who, text):
    """True when `who` occurs in `text` outside a longer ASCII letter / digit run, JSON escapes (`\\n`, `\\\\t`, `\\u000a`, nested to any
    depth) read as the separators they stand for: the detector's definition of the spec's "token"."""
    return bool(TOKEN[who].search(ESC.sub(" ", text)))


class StubbornScrub(H.Scrub):
    """A scrub that cannot remove the username / hostname (it only rewrites the paths): the residual-token case."""

    def text(self, s):
        return H.Scrub(workdir=self.workdir, repo=self.repo, home=self.home, user="\x00no-user", hosts=()).text(s)


def scrub_for(tmp_path, cls=H.Scrub):
    return cls(workdir=tmp_path / "wd", repo=tmp_path / "repo", home=tmp_path / "home", user=USER, hosts=(HOST, f"{HOST}.local"))


def harvest(tmp_path, monkeypatch, runlog="", *, leg="tg1-p426-off-pilot", lever="mtp", namespace="wave2", cls=H.Scrub, leg_reason=None):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
    root = BS.not_started_leg_root(tmp_path / "wd", leg=leg)
    (root / "RUNLOG.md").write_text("REFUSED: power: 96 W\n" + runlog)
    if leg_reason is not None:
        from bench import p426_hooks as ph
        (root / "leg.json").write_text(json.dumps(ph.seal({"leg": leg, "attempt": 1, "state": "NOT_STARTED", "class": "NOT_STARTED",
                                                           "reason": leg_reason, "chain_rc": 2, "started": "2026-10-27T00:00:00Z",
                                                           "ended": "2026-10-27T00:00:01Z"})))
    main, stage = tmp_path / "main", tmp_path / "stage"
    try:
        res = H.harvest_wave2(root, main_root=main, evidence_stage=stage, scrub=scrub_for(tmp_path, cls), secrets={}, lever=lever,
                              namespace=namespace)
    except H.HarvestError as exc:
        res = exc
    return res, main, stage


def published(*roots):
    return {str(p): p.read_text(errors="replace") for r in roots if Path(r).exists() for p in Path(r).rglob("*") if p.is_file()}


# ------------------------------------------------------------------------------------------------ (a) escaped text and separators
ESCAPED = {
    "json-newline": '{"stdout": "PID TTY\\n%s  2587 ?? S 0:00.01 /bin/sh"}',
    "json-newline-nested": '{"o": "{\\"stdout\\": \\"PID\\\\n%s  2587 ?? S\\"}"}',
    "json-tab": '{"stdout": "a\\t%s\\tb"}',
    "json-tab-nested": '{"o": "{\\"stdout\\": \\"a\\\\t%s\\\\tb\\"}"}',
    "json-cr": '{"stdout": "a\\r%s b"}',
    "json-u000a": '{"stdout": "PID\\u000a%s  2587"}',
    "json-u000a-nested": '{"o": "{\\"stdout\\": \\"PID\\\\u000a%s  2587\\"}"}',
    "json-u0009": '{"stdout": "a\\u0009%s b"}',
    "pytest-of": "/private/var/folders/ab/cd/T/pytest-of-%s/pytest-1/test_x0/out.txt",
    "after-hyphen": "build-%s-1",
    "after-underscore": "home_%s_dir",
    "after-dot": "a.%s.b",
}
HELD = {"after-slash": "/Users/%s/work", "after-slash-then-escape": "ls\\n/%s/x"}          # already scrubbed on the baseline


@pytest.mark.parametrize("who", [USER, HOST], ids=["username", "hostname"])
@pytest.mark.parametrize("case", sorted(ESCAPED))
def test_fix_a_name_in_escaped_text_or_after_a_separator_never_publishes(tmp_path, monkeypatch, case, who):
    """[FIX] acceptance 9: a fixture evidence file whose text holds the username / hostname after a JSON `\\n` / `\\t` / `\\r` / `\\uXXXX`
    escape (also as a nested JSON string), or after `-`, `_`, `.`, `/` (`pytest-of-<username>`), publishes with no such token (neither
    `main` nor `evidence`), the token replaced (`<user>` / `localhost`)."""
    res, main, stage = harvest(tmp_path, monkeypatch, ESCAPED[case] % who + "\n")
    assert isinstance(res, dict), res
    files = published(main, stage)
    assert files and any("RUNLOG" in p for p in files)
    leaked = [p for p, text in files.items() if has_token(who, text)]
    assert not leaked, leaked
    assert any(("<user>" if who == USER else "localhost") in text for p, text in files.items() if "RUNLOG" in p)


@pytest.mark.parametrize("who", [USER, HOST], ids=["username", "hostname"])
@pytest.mark.parametrize("case", sorted(HELD))
def test_inv_a_name_after_a_slash_still_never_publishes(tmp_path, monkeypatch, case, who):
    """[INV] the separators the baseline's lookbehind already handles (`/`, and `/` after an escape) keep working."""
    res, main, stage = harvest(tmp_path, monkeypatch, HELD[case] % who + "\n")
    assert isinstance(res, dict), res
    assert not [p for p, t in published(main, stage).items() if has_token(who, t)]


def test_inv_a_name_inside_a_longer_alphanumeric_run_is_not_a_token(tmp_path, monkeypatch):
    """[INV] the boundary the spec states: only a name NOT part of a longer ASCII letter / digit run is a token; `xs32usery` is a word."""
    res, main, stage = harvest(tmp_path, monkeypatch, f"build x{USER}y and {USER}7 and {USER}\n")
    assert isinstance(res, dict), res
    text = next(t for p, t in published(main, stage).items() if "RUNLOG" in p)
    assert f"x{USER}y" in text and f"{USER}7" in text
    assert not has_token(USER, text)


def test_fix_the_same_file_in_a_part2_attempt_publishes_clean_too(tmp_path, monkeypatch):
    """[FIX] the fix is identity-independent: a part-2 attempt (`tg1-m76-st4p2-n16-s1.a1` in `wave2.st4p2`) scrubs the same way."""
    res, main, stage = harvest(tmp_path, monkeypatch, 'PID\\n%s  2587 and pytest-of-%s\n' % (USER, USER), leg="tg1-m76-st4p2-n16-s1",
                               lever="kv", namespace="wave2.st4p2")
    assert isinstance(res, dict), res
    assert (main / "benchmark/results/m76/wave2.st4p2/tg1-m76-st4p2-n16-s1.a1/HARVEST.json").is_file()
    assert not [p for p, t in published(main, stage).items() if has_token(USER, t)]


# ------------------------------------------------------------------------------------------------ residual tokens
def test_fix_a_residual_token_in_a_main_file_refuses_and_publishes_nothing(tmp_path, monkeypatch):
    """[FIX] a token the scrub could not remove, in a file bound for `main` (leg.json), is a refusal kind: the harvest raises, nothing is
    published, and the refusal text never carries the token."""
    res, main, stage = harvest(tmp_path, monkeypatch, cls=StubbornScrub, leg_reason=f"power: 96 W on {USER}\\n{USER}")
    assert isinstance(res, H.HarvestError), res
    assert USER not in str(res) and USER not in " ".join(res.problems)
    assert not (Path(main) / "benchmark").exists() or not any(Path(main).rglob("HARVEST.json"))
    assert not published(stage)


def test_fix_a_residual_token_in_an_evidence_file_is_a_review_item_not_a_refusal(tmp_path, monkeypatch):
    """[FIX] in an `evidence` file the same residual token goes to the review list (as the existing kinds do: the harvest succeeds and the
    operator reviews); the review names the file, never the token."""
    res, main, stage = harvest(tmp_path, monkeypatch, f"PID\\n{USER}  2587 ?? S\n", cls=StubbornScrub)
    assert isinstance(res, dict), res
    blob = json.dumps(res.get("review") or {}) + "\n".join(p.read_text() for p in (tmp_path / "wd").rglob("*.emails.json"))
    review_files = [p for p in (tmp_path / "wd").rglob("*") if p.is_file() and "review" in p.parts]
    mentioned = "RUNLOG" in blob or any("RUNLOG" in p.read_text() for p in review_files)
    assert mentioned, (res.get("review"), review_files)
    assert USER not in blob


def test_inv_a_scrubbable_token_in_a_main_file_still_refuses(tmp_path, monkeypatch):
    """[INV] the baseline: a main record the scrub would change ("not portable at creation") refuses."""
    res, _main, _stage = harvest(tmp_path, monkeypatch, leg_reason=f"power: 96 W on {USER}")
    assert isinstance(res, H.HarvestError)


# ------------------------------------------------------------------------------------------------ (b) the probe's sandbox HOME
RUN = "20261201T120000-0123456789ab"
TAIL = "Library/Caches/go-build/ab/cd"


def publish_text(tmp_path, text):
    scrub = scrub_for(tmp_path)
    _rel, scrubbed, _published, problems = H._publish(text.encode(), "benchmark/results/m76/wave2.st4p2/x/leg.stdout", scrub)
    return scrubbed.decode(), problems


@pytest.mark.parametrize("form", ["absolute", "stack-workdir", "unprefixed"])
def test_fix_the_probe_home_is_published_as_a_placeholder_and_passes_the_pii_check(tmp_path, form):
    """[FIX] acceptance 9: a transcript naming `$STACK_WORKDIR/opencode-probe-v2/run-<id>/home/Library/…` (absolute, with the  # allow-pii-pattern
    `$STACK_WORKDIR/` token, or the unprefixed form) publishes as `$PROBE_HOME/Library/…` and trips no `/home/<name>/` rule."""
    base = {"absolute": f"{tmp_path / 'wd'}/opencode-probe-v2", "stack-workdir": "$STACK_WORKDIR/opencode-probe-v2",
            "unprefixed": "opencode-probe-v2"}[form]
    text = f"go env GOCACHE\n{base}/run-{RUN}/home/{TAIL}\nHOME={base}/run-{RUN}/home\n"
    out, problems = publish_text(tmp_path, text)
    assert f"$PROBE_HOME/{TAIL}" in out and "HOME=$PROBE_HOME\n" in out, out
    assert "/home/" not in out and problems == [], (out, problems)


def test_fix_the_probe_home_placeholder_covers_json_text_too(tmp_path):
    text = json.dumps({"env": {"HOME": f"$STACK_WORKDIR/opencode-probe-v2/run-{RUN}/home"}, "p": f"opencode-probe-v2/run-{RUN}/home/{TAIL}"})
    out, problems = publish_text(tmp_path, text)
    doc = json.loads(out)
    assert doc["env"]["HOME"] == "$PROBE_HOME" and doc["p"] == f"$PROBE_HOME/{TAIL}" and problems == []


def test_inv_the_pii_home_rule_is_unchanged_and_only_the_probes_home_is_a_placeholder(tmp_path):
    """[INV] (no change to the `/home/<name>/` rule): a real-looking home path still trips it; another run directory (`data`, not `home`)
    is not rewritten."""
    out, problems = publish_text(tmp_path, "cat /home/alice/notes.txt\n")  # allow-pii-pattern
    assert problems, out
    out, _problems = publish_text(tmp_path, f"$STACK_WORKDIR/opencode-probe-v2/run-{RUN}/data/{TAIL}\n")
    assert "$PROBE_HOME" not in out and f"run-{RUN}/data/{TAIL}" in out


# ------------------------------------------------------------------------------------------------ (c) the host fingerprint
@pytest.fixture
def host(tmp_path):
    t = type("Host", (), {})()
    t.bin = tmp_path / "agentbin"
    t.bin.mkdir()
    (t.bin / "node").write_text("#!/bin/sh\n")
    (t.bin / "node").chmod(0o755)
    brew = tmp_path / "opt" / "homebrew"                               # Homebrew's prefix = the Cellar's parent (amended, delivery 3)
    t.cellar = brew / "Cellar"
    (t.cellar / "rust" / "1.80.0").mkdir(parents=True)
    t.b1, t.b2 = brew / "bin", tmp_path / "usr" / "local" / "bin"      # Homebrew's bin, then /usr/local/bin (outside the prefix)
    t.b1.mkdir()
    t.b2.mkdir(parents=True)
    os.symlink("../Cellar/rust/1.80.0/bin/cargo", t.b1 / "cargo")
    os.symlink("/usr/local/jamf/bin/jamf", t.b2 / "jamf")
    (t.b2 / "plain").write_text("x")
    t.npm = tmp_path / "node_modules"
    t.npm.mkdir()
    t.home = tmp_path / "home"
    t.home.mkdir()
    return t


def fp(t):
    return he.fingerprint(path=str(t.bin), cellar=t.cellar, bin_dirs=(t.b1, t.b2), npm_global=t.npm, home=t.home)


def test_inv_homebrews_bin_stays_listed(host):
    """[INV] `/opt/homebrew/bin` (the first dir) stays a list of entries."""
    out = fp(host)
    listed = out["bin_dirs"][he.portable(host.b1, host.home)]
    assert listed == ["cargo -> ../Cellar/rust/1.80.0/bin/cargo"]


def test_fix_usr_local_bin_is_recorded_as_a_count_and_a_digest_never_the_names(host):
    """[FIX] acceptance 9: `/usr/local/bin` holding `jamf -> …` records no entry name: `{count, sha256}` of its sorted `name -> target`
    lines."""
    out = fp(host)
    rec = out["bin_dirs"][he.portable(host.b2, host.home)]
    assert isinstance(rec, dict) and set(rec) == {"count", "sha256"}, rec
    assert rec["count"] == 2 and re.fullmatch(r"[0-9a-f]{64}", rec["sha256"])
    text = json.dumps(out)
    assert "jamf" not in text and "plain" not in text and "/usr/local/jamf" not in text
    assert fp(host) == out                                              # deterministic


def test_fix_an_added_entry_is_detected_without_naming_it(host):
    """[FIX] a changed set changes the record and `diff()` names the directory and the counts (never an entry)."""
    before = fp(host)
    (host.b2 / "newtool").write_text("y")
    after = fp(host)
    assert after != before
    rows = he.diff(before, after)
    assert rows, "an added /usr/local/bin entry must be detected"
    label = he.portable(host.b2, host.home)
    assert all(label in r for r in rows if "usr-local-bin" in r) and any(label in r for r in rows)
    text = "\n".join(rows)
    assert "newtool" not in text and "jamf" not in text and "plain" not in text
    assert "2" in text and "3" in text                                   # the counts


def test_fix_a_retargeted_or_removed_entry_is_detected_without_naming_it(host):
    before = fp(host)
    os.unlink(host.b2 / "jamf")
    os.symlink("/usr/local/jamf/bin/jamf2", host.b2 / "jamf")           # same count, another target
    rows = he.diff(before, fp(host))
    assert rows and not any(w in "\n".join(rows) for w in ("jamf", "plain"))
    os.unlink(host.b2 / "plain")
    rows = he.diff(before, fp(host))
    assert rows and not any(w in "\n".join(rows) for w in ("jamf", "plain"))


def test_inv_an_unchanged_host_diffs_empty(host):
    assert he.diff(fp(host), fp(host)) == []


def test_fix_an_old_shape_baseline_is_a_shape_change_never_host_drift(host):
    """[FIX] a recorded baseline of the old shape (a list of names) compared to a new one is reported as a shape change — and, even so,
    names no entry."""
    new = fp(host)
    old = json.loads(json.dumps(new))
    old["bin_dirs"][he.portable(host.b2, host.home)] = ["jamf -> /usr/local/jamf/bin/jamf", "plain"]
    rows = he.diff(old, new)
    assert rows and any("shape" in r.lower() for r in rows), rows
    assert not any(w in "\n".join(rows) for w in ("jamf", "plain")), rows
    assert not any(r.startswith("Homebrew Cellar") for r in rows)
    assert hashlib.sha256(json.dumps(old, sort_keys=True).encode()).hexdigest() != hashlib.sha256(json.dumps(new, sort_keys=True).encode()).hexdigest()
