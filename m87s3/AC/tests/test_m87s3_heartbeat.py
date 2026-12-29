"""One short test of the C508 heartbeat: who gets a KeepAlive in a step."""

from queue import Queue
from types import SimpleNamespace

from mlx_vlm import server


def _rg():
    rg = server.ResponseGenerator.__new__(server.ResponseGenerator)
    rg._cancelled = set()
    return rg


def _kinds(q):
    return [type(q.get_nowait()).__name__ for _ in range(q.qsize())]


def test_only_a_live_row_without_a_token_gets_a_keepalive():
    streamer = SimpleNamespace(advance=lambda tok, fr: "x", finalize=lambda: "")
    decoding, finishing, failing, reading = Queue(), Queue(), Queue(), Queue()
    active = {
        1: {"rqueue": decoding, "streamer": streamer},
        2: {"rqueue": finishing, "streamer": streamer},
        3: {"rqueue": failing, "streamer": streamer},
        4: {"rqueue": reading},
    }
    ok = SimpleNamespace(uid=1, token=5, finish_reason=None, token_logprob=-1.0)
    done = SimpleNamespace(uid=2, token=6, finish_reason="stop", token_logprob=-1.0)
    bad = SimpleNamespace(
        uid=3,
        token=None,
        finish_reason="error",
        token_logprob=0.0,
        error=RuntimeError("row failed"),
    )
    removed = []
    engine = SimpleNamespace(
        next=lambda **kw: ([], [ok, done, bad]), remove=removed.append
    )
    _rg()._step(engine, active)
    assert sorted(active) == [1, 4] and removed == [3]
    assert "KeepAlive" not in _kinds(decoding)
    assert "KeepAlive" not in _kinds(finishing)  # finished: token, then None
    assert "KeepAlive" not in _kinds(failing)  # failed: the error only
    assert _kinds(reading) == ["KeepAlive"]
