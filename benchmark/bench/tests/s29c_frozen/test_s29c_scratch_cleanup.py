"""The Docker tests leave nothing under `$STACK_WORKDIR` (L83): their `ctx` fixture removes every work root it handed out."""
import inspect
from pathlib import Path

from . import test_s29c_t1_docker as D


def _ctx(factory):
    """The module's own fixture function, driven by hand (no Docker: `docker_env` is stubbed by the caller)."""
    fn = D.ctx
    fn = getattr(fn, "__wrapped__", None) or getattr(fn, "_fixture_function", None) or fn.__pytest_wrapped__.obj
    out = fn(factory)
    return out if inspect.isgenerator(out) else iter([out])


def test_every_work_root_is_removed_at_the_end(tmp_path, tmp_path_factory, monkeypatch):
    monkeypatch.setenv("STACK_WORKDIR", str(tmp_path / "wd"))
    monkeypatch.setattr(D.S, "docker_env", lambda: None)
    monkeypatch.setattr(D.S, "make_corpus", lambda: None)

    def refuse(_):
        raise D.TransportAbort("under TMPDIR")

    monkeypatch.setattr(D.tg, "refuse_tmp_source", refuse)
    gen = _ctx(tmp_path_factory)
    ctx = next(gen)
    roots = [D._scratch(ctx, "ref-rust"), D._scratch(ctx, "neg-rust-0")]
    for root in roots:
        assert root.is_dir() and Path(tmp_path / "wd" / "s29c-test") in root.parents
        (root / "target").mkdir()
        (root / "target" / "a").write_text("x")
    assert next(gen, None) is None
    assert [r for r in roots if r.exists()] == []
    assert not list((tmp_path / "wd").rglob("*.*")) and not any((tmp_path / "wd" / "s29c-test").glob("*"))
