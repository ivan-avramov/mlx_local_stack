"""Controller observations of the fake probe's public completion file."""
import json
import sys

import pytest

from bench.tests import b2_frozen_support as support


@pytest.fixture
def probe(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    worker = dict(pid=1, create_time=1.0, model_path=support.HF, registry_sha256="a" * 64)
    (state / "worker.json").write_text(json.dumps(worker))
    for key, value in support.barrier_env(state, draft=False).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("STACK_WORKDIR", str(state))

    out = tmp_path / "rows.jsonl"
    ack = tmp_path / "manifest.ack"
    done = tmp_path / "rows.item0.done"

    def answer(paths, cancel):
        response = paths[-1]
        announcement = {
            ack: out.with_suffix(".manifest.json"),
            done.with_suffix(".go"): done.with_suffix(".ready"),
            done.with_suffix(".continue"): done,
        }[response]
        assert announcement.is_file()
        response.touch()
        return response

    monkeypatch.setattr(support, "_wait_any", answer)
    argv = ["--model", support.MODEL, "--items", "one", "--lang", "python", "--seed-base", "1001",
            "--out", str(out), "--manifest-ack", str(ack), "--cancel-file", str(tmp_path / "cancel"),
            "--attempt", "3", "--attempt-rerun-index", "2", "--frozen-prompt-date", support.EPOCH_DATE]
    return argv, done


def record(passed, nonconv_kind):
    return dict(id="python/one", attempt_id="python/one#3.2", passed=passed, nonconv_kind=nonconv_kind,
                evidence={}, receipts=None, final_tree=None)


def test_done_is_complete_at_first_visibility(probe):
    argv, done = probe
    first_read = []

    # Sample after native calls, including the call that creates the directory entry.
    # Capture bytes synchronously so the writer can finish even if they are malformed.
    def reader(frame, event, arg):
        if event == "c_return" and not first_read and done.exists():
            first_read.append(done.read_bytes())

    previous = sys.getprofile()
    try:
        sys.setprofile(reader)
        assert support.probe_main(argv) == 0
    finally:
        sys.setprofile(previous)
    assert first_read, "controller never observed the public .done path"
    assert first_read[0], "public .done was empty on first visibility"
    assert json.loads(first_read[0].decode("utf-8")) == record(True, None)


@pytest.mark.parametrize("stalled", [False, True], ids=["completed", "injected-stall"])
def test_done_preserves_record(probe, stalled):
    argv, done = probe
    if stalled:
        argv += ["--inject-stall-item", "python/one", "--inject-stall-s", "1"]
    assert support.probe_main(argv) == 0
    assert json.loads(done.read_text(encoding="utf-8")) == record(not stalled, "stalled" if stalled else None)
    assert {p.name for p in done.parent.iterdir()} == {
        "state", "manifest.ack", "rows.manifest.json", "rows.jsonl",
        "rows.item0.ready", "rows.item0.go", "rows.item0.done", "rows.item0.continue",
    }


def test_existing_done_refuses_and_preserves_bytes(probe):
    argv, done = probe
    original = b'{"id":"previous completion"}\n'
    done.write_bytes(original)
    try:
        rc = support.probe_main(argv)
    except AssertionError:
        raise
    except SystemExit as exc:
        assert exc.code not in (None, 0)
    except Exception:
        pass
    else:
        assert rc not in (None, 0), "probe accepted a duplicate completion"
    assert (done.parent / "rows.jsonl").is_file()
    assert done.read_bytes() == original
    assert {p.name for p in done.parent.iterdir()} == {
        "state", "manifest.ack", "rows.manifest.json", "rows.jsonl",
        "rows.item0.ready", "rows.item0.go", "rows.item0.done",
    }
