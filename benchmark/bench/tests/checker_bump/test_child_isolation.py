"""P16 checker: the stage 1 child must hold stage 1's code only -- no module of the installed fork reachable."""
from __future__ import annotations

from bench.tests import m87_s1_impl_support as S


def test_a_module_stage_1_does_not_have_is_not_importable_in_the_child(tmp_path):
    r = S.run_on_stage1(tmp_path, "import importlib.util\n"
                        "s = importlib.util.find_spec('mlx_vlm.prompt_provenance')\n"
                        "out = {'origin': s and s.origin, 'path': list(mlx_vlm.__path__), "
                        "'finders': [repr(f) for f in sys.meta_path]}")
    assert r["origin"] is None, r
