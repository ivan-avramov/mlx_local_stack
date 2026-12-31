"""P16 checker: the fake world's rendering check can still refuse, and the new facts fail for the right reason."""
from __future__ import annotations

import os

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S
from bench.tests import test_m87_s1_impl_v025 as V

I1 = MS._i1()


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("bump")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STACK_WORKDIR", str(root / "workdir"))
        return S.make_world(root, mp)


@pytest.mark.parametrize("side", [0, 1])
def test_an_edited_pin_refuses_that_side_only(world, side):
    pins = world["forks"]["mlx-vlm"]
    recs = V.pin_recs({"old": pins[0], "new1": pins[1], "new2": pins[1], "new4": pins[1]})
    clean = MS.retention_render_identity(recs, world["source_reader"])
    assert clean["identical"] is True and clean["mlx_vlm"]["revision"] == S.installed_vlm_pin(), clean["problems"]
    r = MS.retention_render_identity(recs, V.edited_reader(world, pins[side], *V.edit_def("_retention_boundary")))
    assert r["identical"] is False
    assert r["per_pin"][pins[side]]["identical"] is False and r["per_pin"][pins[1 - side]]["identical"] is True


def test_the_stage_1_child_imports_stage_1_code_and_cannot_fail_silently(tmp_path):
    before = dict(os.environ)
    (tmp_path / "a").mkdir()
    r = S.run_on_stage1(tmp_path / "a", "import importlib\n"
                        "for m in ('mlx_vlm.server.openai', 'mlx_vlm.generate.common', 'mlx_vlm.prompt_utils', "
                        "'mlx_vlm.apc'):\n    importlib.import_module(m)\n"
                        "out = {n: getattr(m, '__file__', None) for n, m in list(sys.modules.items()) "
                        "if n.split('.')[0] == 'mlx_vlm'}")
    root = str((tmp_path / "a").resolve())
    foreign = {n: f for n, f in r.items() if f and not f.startswith(root)}
    assert len(r) > 10 and not foreign, foreign
    (tmp_path / "b").mkdir()
    with pytest.raises(AssertionError, match="boom"):
        S.run_on_stage1(tmp_path / "b", "raise RuntimeError('boom')")
    assert dict(os.environ) == before


def test_the_r1_refusal_test_does_not_pass_on_missing_pin_objects(monkeypatch):
    """The test claims R1's RENDERING refuses stage 1's arms; a store holding neither pin must not satisfy it."""
    pytest.importorskip("mlx_vlm.prompt_provenance")

    def absent(pin):
        raise I1.PinObjectMissing(f"pin {pin} is absent")
    monkeypatch.setattr(MS, "default_source_reader", absent)
    MS._RENDER_MEMO.clear()
    with pytest.raises(AssertionError):
        V.test_a_release_with_another_rendering_refuses_the_stage_1_arms()


def test_r1_refusal_is_a_source_difference_at_both_real_pins():
    pytest.importorskip("mlx_vlm.prompt_provenance")
    r = MS.retention_render_identity(V.pin_recs(V.REAL_ARM_PINS))
    for pin in (S.REAL_VLM_OLD, S.REAL_VLM_NEW):
        assert r["per_pin"][pin]["differ"] and "missing_object" not in r["per_pin"][pin], r["per_pin"][pin]
