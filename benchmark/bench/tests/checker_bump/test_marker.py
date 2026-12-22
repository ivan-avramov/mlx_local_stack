"""P16 checker: is `mlx_vlm.prompt_provenance` (the new R1 test's skip marker) really absent before release R1?"""
from __future__ import annotations

import subprocess

import pytest

from bench import m87_s1_served as MS
from bench.tests import m87_s1_impl_support as S


@pytest.mark.parametrize("pin", [S.REAL_VLM_OLD, S.REAL_VLM_NEW])
def test_the_skip_marker_is_absent_before_r1(pin):
    r = subprocess.run(["git", "-C", str(MS.VLM_REPO), "ls-tree", "--name-only", pin, "mlx_vlm/prompt_provenance.py"],
                       capture_output=True, text=True, check=True)
    assert r.stdout == "", f"{pin[:8]} already holds the marker"
