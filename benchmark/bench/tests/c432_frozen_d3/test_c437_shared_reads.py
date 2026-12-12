"""C437 (operator ruling): parallel workers may READ exactly two named shared inputs under `$STACK_WORKDIR` and nothing else
shared; writes there, and any other access to shared host paths, stay fenced -- in the worker and in its children."""

import json

import pytest

from bench.tests.c432_frozen import toy
from bench.tests.c432_frozen_d3.conftest import (POLICY, SHARED_READ_REASON, SHARED_READ_ROOTS, SHARED_READS_POLICY_KEY,
                                                 toy_policy)

A, B = SHARED_READ_ROOTS
HEAD = "import os, subprocess, sys\nfrom pathlib import Path\nWD = Path(os.environ['C432_REAL_WD'])\n"


def py_child(code):
    return f"subprocess.run([sys.executable, '-c', {code!r}], check=True)\n"


# name -> (body of the test, must it pass in a parallel worker)
CASES = {
    "read_a": (f"assert (WD / {A!r} / 'f.txt').read_text() == 'a'", True),
    "read_b": (f"assert (WD / {B!r} / 'f.txt').read_text() == 'b'", True),
    "read_binary": (f"assert (WD / {A!r} / 'f.txt').read_bytes() == b'a'", True),
    "read_scandir": (f"assert [e.name for e in os.scandir(WD / {A!r})] == ['f.txt']", True),
    "read_listdir_nested": (f"assert os.listdir(WD / {B!r} / 'sub') == ['g.txt']", True),
    "read_by_child": ("p = subprocess.run([sys.executable, '-c', 'import os; print(open(os.environ[\"C432_REAL_WD\"] + "
                      f"\"/{A}/f.txt\").read())'], check=True, capture_output=True, text=True); assert p.stdout.strip() == 'a'", True),
    "read_other": ("(WD / 'other' / 'secret.txt').read_text()", False),
    "list_workdir_root": ("os.listdir(WD)", False),
    "write_new_in_a": (f"(WD / {A!r} / 'new.txt').write_text('x')", False),
    "write_new_in_b": (f"(WD / {B!r} / 'new.txt').write_text('x')", False),
    "overwrite_in_a": (f"(WD / {A!r} / 'f.txt').write_text('x')", False),
    "append_in_a": (f"open(WD / {A!r} / 'f.txt', 'a').close()", False),
    "read_write_mode_in_b": (f"open(WD / {B!r} / 'f.txt', 'r+').close()", False),
    "exclusive_create_in_a": (f"open(WD / {A!r} / 'x.txt', 'x').close()", False),
    "os_open_wronly_in_a": (f"os.close(os.open(WD / {A!r} / 'f.txt', os.O_WRONLY))", False),
    "mkdir_in_b": (f"os.mkdir(WD / {B!r} / 'newdir')", False),
    "remove_in_a": (f"os.remove(WD / {A!r} / 'f.txt')", False),
    "rename_in_b": (f"os.rename(WD / {B!r} / 'f.txt', WD / {B!r} / 'h.txt')", False),
    "rename_into_a": (f"os.rename(WD / 'other' / 'secret.txt', WD / {A!r} / 'in.txt')", False),
    "write_by_child": (f"subprocess.run([sys.executable, '-c', 'import os; open(os.environ[\"C432_REAL_WD\"] + \"/{A}/c.txt\", \"w\").write(\"x\")'], check=True)", False),
}


def module_source():
    out = [HEAD]
    for name, (body, _ok) in CASES.items():
        out.append(f"def test_{name}():\n    {body}\n")
    return "\n".join(out)


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    scheduler = toy.scheduler_path(tmp_path_factory)
    daemon = toy.FakeDocker()
    root = tmp_path_factory.mktemp("c437")
    bench = toy.make_tree(root, {"sh/test_shared.py": module_source(), "sh/__init__.py": ""})
    wd = root / "work"
    for name, text in ((A, "a"), (B, "b")):
        (wd / name).mkdir()
        (wd / name / "f.txt").write_text(text)
    (wd / B / "sub").mkdir()
    (wd / B / "sub" / "g.txt").write_text("g")
    (wd / "other").mkdir()
    (wd / "other" / "secret.txt").write_text("s")
    toy_policy(bench, **({SHARED_READS_POLICY_KEY: list(SHARED_READ_ROOTS)} if SHARED_READS_POLICY_KEY else {}))
    toy.approve(bench, "sh/test_shared.py")
    path = bench / POLICY
    doc = json.loads(path.read_text())
    doc["approved"]["bench/tests/sh/test_shared.py"]["reason"] = f"{SHARED_READ_REASON}: reads {A} and {B}"
    path.write_text(json.dumps(doc))
    res = toy.run_gate(bench, 2, scheduler=scheduler, daemon=daemon)
    failed = {n for _c, n in toy.failing(res.junit)} if res.junit.is_file() else None
    yield dict(res=res, failed=failed, rows=toy.items(root), wd=wd)
    daemon.close()


@pytest.mark.parametrize("name", [n for n, (_b, ok) in CASES.items() if ok])
def test_a_read_of_a_named_shared_input_passes_in_a_parallel_worker(shared, name):
    """[new] C437: reads of exactly the two named inputs (file, directory listing, nested, from a Python child) pass."""
    assert shared["failed"] is not None, shared["res"].out[-800:]
    assert f"test_{name}" not in shared["failed"]
    assert toy.lane_of(shared["rows"], "test_shared.py") == {"parallel"}


_GONE = pytest.mark.skip(reason="RETIRED (C443): read-only enforcement of the two shared inputs and the fence configuration are removed; "
                                "reads stay allowed by classification")


@_GONE
@pytest.mark.parametrize("name", [n for n, (_b, ok) in CASES.items() if not ok])
def test_every_write_and_every_other_shared_path_access_still_fails(shared, name):
    """[new] C437: any write or mutation under the two roots (all modes, rename in or out, from a child) and any access to
    another shared path is refused: the test fails."""
    assert shared["failed"] is not None, shared["res"].out[-800:]
    assert f"test_{name}" in shared["failed"]


@_GONE
def test_the_two_inputs_are_untouched_after_the_run(shared):
    """[new] C437: nothing wrote there (the premise of the ruling: nothing writes during a gate)."""
    wd = shared["wd"]
    assert (wd / A / "f.txt").read_text() == "a" and sorted(p.name for p in (wd / A).iterdir()) == ["f.txt"]
    assert sorted(p.name for p in (wd / B).iterdir()) == ["f.txt", "sub"]


@_GONE
def test_the_fence_configuration_names_the_read_only_roots(shared):
    """[new] Design 8 / C437: the receipt's fence configuration records the allowed read roots."""
    receipt = json.loads((shared["res"].evidence / "suite-receipt.json").read_text())
    text = json.dumps(receipt.get("fences")).lower()
    assert "read" in text, receipt.get("fences")
