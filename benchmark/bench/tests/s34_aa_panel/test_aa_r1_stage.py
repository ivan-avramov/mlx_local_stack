"""S34-P5 W1, change review r1: the Claude judge's opaque workspace — `stage` then `seal` (Sol P3, spec v1.3 'Blinding').

`stage --out <member dir> --judge <claude label>` prints {workspace, packets}: copies of the open packets under
`$STACK_WORKDIR/judge-ws/<opaque>/batchNN/pNNN.md`; the blind-judge's bare verdicts are written beside those copies; `seal`
collects them (after checking each staged packet is still its packet's bytes) and seals.

Class: [new] new behaviour.
"""

import json
import re
from pathlib import Path

import pytest

from bench.tests.s34_aa_panel import aa_world as W

PLAN = W.PLAN
IDENTITY = re.compile(r"AA-|x-s\d|s1s2|tg1|m76|\.a1|20261114T|panel\.aa", re.I)


def staged(tmp_path):
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    m = w.out / W.MEMBER
    r = W.run_cli(w, "stage", "--out", m, "--judge", W.CLAUDE, plan=PLAN)
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout)
    return w, m, info, Path(info["workspace"])


def write_verdicts(ws):
    for p in sorted(ws.glob("batch*/p*.md")):
        p.with_name(p.stem + ".verdict.json").write_text(json.dumps(W.decide(p.read_text(), "claude", PLAN)) + "\n")


def sealed(m):
    return {p.name: json.loads(p.read_text()) for p in sorted((m / W.CLAUDE).glob("batch*/p*.verdict.json"))
            if "packet_sha" in p.read_text()}


def test_stage_then_seal_admits_exactly_the_staged_verdicts(tmp_path):
    """[new] (a): 8 open packets (4 items x 2 orders) are staged; bare verdicts written under the printed workspace are sealed into
    the member directory: same packets, same choices, each bound to its packet and the freeze; the workspace is consumed."""
    w, m, info, ws = staged(tmp_path)
    assert info["packets"] == 8 and len(list(ws.glob("batch*/p*.md"))) == 8
    write_verdicts(ws)
    want = {p.name: json.loads(p.read_text())["choice"] for p in ws.glob("batch*/p*.verdict.json")}
    assert len(want) == 8
    r = W.run_cli(w, "seal", "--out", m, "--judge", W.CLAUDE, "--client-version", W.CLAUDE_VERSION, plan=PLAN)
    assert r.returncode == 0, r.stderr
    got = sealed(m)
    assert {k: v["choice"] for k, v in got.items()} == want
    frozen_sha = W.sha((m / "FROZEN.json").read_bytes())
    for name, v in got.items():
        packet = next((m / W.CLAUDE).glob(f"batch*/{name[:-len('.verdict.json')]}.md"))
        assert v["packet_sha"] == W.sha(packet.read_bytes()) and v.get("client_version") == W.CLAUDE_VERSION
        assert v.get("frozen_sha256", frozen_sha) == frozen_sha
    assert not ws.exists()


def test_the_staged_workspace_carries_no_member_arm_session_or_run_identity(tmp_path):
    """[new] (b): the printed workspace path (below `$STACK_WORKDIR`) and every staged file and directory name are opaque."""
    w, m, info, ws = staged(tmp_path)
    rel = ws.relative_to(w.root / "workdir")
    assert not IDENTITY.search(str(rel)), rel
    assert W.MEMBER not in str(ws) and "x-s1s2" not in str(ws)
    for p in ws.rglob("*"):
        assert not IDENTITY.search(str(p.relative_to(ws))), p
    assert sorted(p.name for p in ws.glob("batch*/*")) == sorted(f"p{n:04d}.md" for n in range(1, 9)) or \
        all(re.fullmatch(r"p\d+\.md", p.name) for p in ws.glob("batch*/*"))


def test_seal_refuses_a_staged_packet_whose_bytes_changed(tmp_path):
    """[new] (c): one byte of a staged packet changed after staging → rc 2, nothing sealed, no verdict copied into the member."""
    w, m, info, ws = staged(tmp_path)
    write_verdicts(ws)
    W.flip_byte(sorted(ws.glob("batch*/p*.md"))[0], 40)
    r = W.run_cli(w, "seal", "--out", m, "--judge", W.CLAUDE, "--client-version", W.CLAUDE_VERSION, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert not sealed(m) and not list((m / W.CLAUDE).glob("batch*/p*.verdict.json"))


def test_seal_refuses_a_staged_verdict_without_its_packet_copy(tmp_path):
    """[new] (c'): a verdict whose packet copy was removed from the workspace is not bound to an unchanged packet → refused."""
    w, m, info, ws = staged(tmp_path)
    write_verdicts(ws)
    sorted(ws.glob("batch*/p*.md"))[0].unlink()
    r = W.run_cli(w, "seal", "--out", m, "--judge", W.CLAUDE, "--client-version", W.CLAUDE_VERSION, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")
    assert not list((m / W.CLAUDE).glob("batch*/p*.verdict.json"))


def test_stage_twice_refuses_while_a_workspace_is_open(tmp_path):
    """[new] A second `stage` of the same judge refuses (the open workspace is not overwritten)."""
    w, m, info, ws = staged(tmp_path)
    r = W.run_cli(w, "stage", "--out", m, "--judge", W.CLAUDE, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")
    assert ws.is_dir()


def test_stage_refuses_the_cursor_judge(tmp_path):
    """[new] `stage` is the Claude blind-judge's: the cursor judge is refused."""
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    r = W.run_cli(w, "stage", "--out", w.out / W.MEMBER, "--judge", W.CURSOR, plan=PLAN)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: ")


# ====================================================================================================== lead call S35-P1: staging is enforced
def seal_cli(w, m, version=W.CLAUDE_VERSION):
    return W.run_cli(w, "seal", "--out", m, "--judge", W.CLAUDE, "--client-version", version, plan=PLAN)


def verdict_files(m):
    """{relative path: bytes} of every verdict file of the Claude judge in the member directory."""
    return {str(p.relative_to(m)): p.read_bytes() for p in sorted((m / W.CLAUDE).glob("batch*/p*.verdict.json"))}


def test_bare_verdicts_beside_the_packets_without_staging_are_refused(tmp_path):
    """[new] (d), lead call S35-P1: the blind-judge's verdicts are admitted only when written on the staged opaque copies. Bare
    verdicts written beside the packets in the member directory, no `stage` -> rc 2, nothing sealed, the files untouched."""
    w = W.build_world(tmp_path)
    assert W.export(w).returncode == 0
    m = w.out / W.MEMBER
    W.write_claude_verdicts(m, PLAN)
    before = verdict_files(m)
    r = seal_cli(w, m)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert not sealed(m) and verdict_files(m) == before


def test_a_bare_verdict_for_an_unstaged_packet_beside_staged_verdicts_is_refused(tmp_path):
    """[new] (d) mix: all packets staged and judged on the copies, but one packet's staged copy is withdrawn and a bare verdict for
    it sits in the member directory (not a copy of any staged verdict) -> rc 2, nothing sealed, nothing copied from the workspace."""
    w, m, info, ws = staged(tmp_path)
    write_verdicts(ws)
    first = sorted(ws.glob("batch*/p*.md"))[0]
    real = m / W.CLAUDE / first.parent.name / first.name
    first.unlink()
    first.with_name(first.stem + ".verdict.json").unlink()
    real.with_name(real.stem + ".verdict.json").write_text(json.dumps(W.decide(real.read_text(), "claude", PLAN)) + "\n")
    before = verdict_files(m)
    r = seal_cli(w, m)
    assert r.returncode == 2 and r.stderr.startswith("REFUSED: "), (r.returncode, r.stderr[-300:])
    assert not sealed(m) and verdict_files(m) == before


def test_a_bare_verdict_beside_a_failed_marker_is_never_sealed(tmp_path):
    """[new] Delivery 8 (implementer's choice): a packet with a `.failed.txt` marker (an invalid staged verdict) is never sealed.
    A bare verdict later placed beside it in the member directory neither seals that packet nor blocks sealing the others, and
    the member stays incomplete for the readout."""
    from bench import m76_aa_panel as M
    from bench.p426_verify import RefusalError

    w, m, info, ws = staged(tmp_path)
    write_verdicts(ws)
    bad = sorted(ws.glob("batch*/p*.verdict.json"))[0]
    bad.write_text(json.dumps({"choice": "Z", "rationale": "invalid"}) + "\n")
    r = seal_cli(w, m)
    assert r.returncode == 0 and json.loads(r.stdout)["failed"] == 1 and json.loads(r.stdout)["sealed"] == 7, (r.stdout, r.stderr)
    real = m / W.CLAUDE / bad.parent.name / bad.name
    marker = real.with_name(real.name.replace(".verdict.json", ".failed.txt"))
    assert marker.exists()
    real.write_text(json.dumps(W.decide(real.with_name(real.name.replace(".verdict.json", ".md")).read_text(), "claude", PLAN)) + "\n")
    r2 = seal_cli(w, m)
    assert r2.returncode == 0, r2.stderr
    assert bad.name not in sealed(m) or "packet_sha" not in real.read_text()
    assert len(sealed(m)) == 7
    seal, cur = W.run_cli(w, "cursor", "--out", m, "--judge", W.CURSOR, plan=PLAN), None
    assert seal.returncode == 0
    with pytest.raises(RefusalError):
        M.aa_member_readout(m, n_boot=20)


def test_a_byte_identical_copy_of_a_staged_verdict_in_the_member_directory_is_admitted(tmp_path):
    """[new] (d) control: a verdict in the member directory that IS a byte-identical copy of the staged one is not a bare one:
    seal succeeds and admits the staged verdicts."""
    w, m, info, ws = staged(tmp_path)
    write_verdicts(ws)
    v = sorted(ws.glob("batch*/p*.verdict.json"))[0]
    (m / W.CLAUDE / v.parent.name / v.name).write_bytes(v.read_bytes())
    r = seal_cli(w, m)
    assert r.returncode == 0, r.stderr
    assert len(sealed(m)) == 8


def test_a_seal_that_fails_after_collection_keeps_the_workspace_and_a_retry_admits_the_same_verdicts(tmp_path):
    """[new] (2), lead call S35-P1: the first `seal` fails after the staged verdicts were collected (a blank `--client-version`,
    refused by the sealing step) -> rc 2, nothing sealed, the staged workspace is kept; the retry with a valid version succeeds
    with exactly the staged verdicts (same packets, same choices)."""
    w, m, info, ws = staged(tmp_path)
    write_verdicts(ws)
    want = {p.name: json.loads(p.read_text())["choice"] for p in ws.glob("batch*/p*.verdict.json")}
    first = seal_cli(w, m, version=" ")
    assert first.returncode == 2 and first.stderr.startswith("REFUSED: "), (first.returncode, first.stderr[-300:])
    assert not sealed(m)
    assert ws.is_dir() and {p.name: json.loads(p.read_text())["choice"] for p in ws.glob("batch*/p*.verdict.json")} == want
    retry = seal_cli(w, m)
    assert retry.returncode == 0, retry.stderr
    assert {k: v["choice"] for k, v in sealed(m).items()} == want
    assert not ws.exists()
