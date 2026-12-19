"""L57: the freeze loads a vision model's processor the way the served worker does — the model class is resolved first
(`mlx_vlm.utils.get_model_and_args`, which registers the fork's processor classes), then `AutoProcessor` from local files."""

import sys
import types

from bench import r1_identity as R


def test_default_processor_registers_the_model_class_before_autoprocessor(monkeypatch, tmp_path):
    calls = []
    utils = types.ModuleType("mlx_vlm.utils")
    utils.load_config = lambda path, **kw: calls.append(("load_config", str(path))) or {"model_type": "qwen3_5_moe"}
    utils.get_model_and_args = lambda config, **kw: calls.append(("get_model_and_args", config["model_type"])) or (None, None)
    pkg = types.ModuleType("mlx_vlm")
    pkg.utils = utils
    monkeypatch.setitem(sys.modules, "mlx_vlm", pkg)
    monkeypatch.setitem(sys.modules, "mlx_vlm.utils", utils)
    hub = types.ModuleType("huggingface_hub")
    hub.snapshot_download = lambda repo, local_files_only=False: calls.append(("snapshot", repo, local_files_only)) or str(tmp_path)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    tf = types.ModuleType("transformers")

    class AutoProcessor:
        @staticmethod
        def from_pretrained(path, **kw):
            calls.append(("AutoProcessor", str(path), kw.get("local_files_only")))
            return "processor"

    tf.AutoProcessor = AutoProcessor
    monkeypatch.setitem(sys.modules, "transformers", tf)
    assert R.default_processor("org/Example-Vision-Model") == "processor"
    names = [c[0] for c in calls]
    assert names.index("get_model_and_args") < names.index("AutoProcessor")
    assert ("snapshot", "org/Example-Vision-Model", True) in calls
    assert ("AutoProcessor", str(tmp_path), True) in calls


def test_a_local_snapshot_directory_is_used_as_given(monkeypatch, tmp_path):
    calls = []
    utils = types.ModuleType("mlx_vlm.utils")
    utils.load_config = lambda path, **kw: {"model_type": "qwen3_5_moe"}
    utils.get_model_and_args = lambda config, **kw: (None, None)
    pkg = types.ModuleType("mlx_vlm")
    pkg.utils = utils
    monkeypatch.setitem(sys.modules, "mlx_vlm", pkg)
    monkeypatch.setitem(sys.modules, "mlx_vlm.utils", utils)
    hub = types.ModuleType("huggingface_hub")
    hub.snapshot_download = lambda *a, **k: calls.append("snapshot") or "unused"
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    tf = types.ModuleType("transformers")
    tf.AutoProcessor = type("AutoProcessor", (), {"from_pretrained": staticmethod(lambda path, **kw: str(path))})
    monkeypatch.setitem(sys.modules, "transformers", tf)
    assert R.default_processor(str(tmp_path)) == str(tmp_path) and calls == []
