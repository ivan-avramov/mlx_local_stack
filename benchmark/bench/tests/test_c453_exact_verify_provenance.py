"""C453 (M86 W4 adoption follow-up): the exact-verify threshold `tq4_exact_verify_below` is provenance.

V (`tq4_attention: m72_v1`) and V_T (the same + `tq4_exact_verify_below: T`) serve different bytes below T, so rows at
different thresholds never pool and never compare. The control joins the fingerprint at v10 (pre-v10 manifests read
`off`: every earlier row ran without the key); the live worker's `--tq4-exact-verify-below` flag is the serving truth
(absent = `off`; mlx-serve writes the flag only when the registry key is set), the registry the fallback, a
disagreement refuses (C35 tripwire), a malformed value refuses.
"""
import pytest
import yaml

import bench.provenance as P

KEY = "tq4_exact_verify_below"
_WORKER = ["python", "-m", "mlx_vlm.server", "--model", "caslca/modelX-4bit", "--port", "8091",
           "--tq4-attention", "m72_v1"]


def _registry(tmp_path, value="absent"):
    entry = {"name": "modelX", "hf_path": "caslca/modelX-4bit", "tq4_attention": "m72_v1"}
    if value != "absent":
        entry[KEY] = value
    p = tmp_path / "c453_reg.yaml"
    p.write_text(yaml.safe_dump({"models": [entry], "mlx_port": 8091}))
    return str(p)


def _resolve(tmp_path, value="absent", argv=None):
    return P.registry_tq4_exact_verify_below(
        "modelX", _registry(tmp_path, value),
        worker_lookup=(lambda: [argv]) if argv is not None else (lambda: None))


def _man(v, thr=None, **rt):
    runtime = dict(rt)
    if v >= 7:
        runtime.update({"lazy_prompt_embeddings": False, "attention_policy": "auto"})
    if v >= 8:
        runtime["mtp_verify_scan"] = "joint_v1"
    if v >= 9:
        runtime["tq4_attention"] = "m72_v1"
    if thr is not None:
        runtime[KEY] = thr
    return {"sampling_profile": "deployed", "fingerprint_version": v, "sampling": {}, "kv": {}, "runtime": runtime}


# --------------------------------------------------------------------------- the version table
def test_fingerprint_version_is_10_and_the_control_is_introduced_at_10():
    assert P.FINGERPRINT_VERSION == 10
    assert P._SERVING_CONTROLS[KEY] == (10, "off")


@pytest.mark.parametrize("v", [1, 8, 9])
def test_pre_v10_manifests_read_off(v):
    assert P.control_of(_man(v), KEY) == ("off", "default-pre-v10")
    assert P.control_of(_man(v, "65536"), KEY) == ("off", "default-pre-v10")


def test_v10_manifest_reports_its_value_and_unknown_when_missing():
    assert P.control_of(_man(10, "65536"), KEY)[0] == "65536"
    assert P.control_of(_man(10, "off"), KEY)[0] == "off"
    assert P.control_of(_man(10), KEY)[0] == "unknown"


# --------------------------------------------------------------------------- pooling
@pytest.mark.parametrize("a,b,ok", [
    ("off", "off", True),
    ("65536", "65536", True),
    ("off", "65536", False),
    ("65536", "131072", False),
])
def test_rows_at_different_thresholds_never_pool(a, b, ok):
    assert P.is_compatible(_man(10, a), _man(10, b)) is ok


def test_a_v9_row_pools_with_a_v10_row_without_the_key_but_not_with_one_that_has_it():
    assert P.is_compatible(_man(9), _man(10, "off")) is True
    assert P.is_compatible(_man(9), _man(10, "65536")) is False


def test_an_unresolved_v10_row_pools_with_nothing():
    assert P.is_compatible(_man(10), _man(10)) is False


def test_fingerprint_carries_the_threshold():
    assert P.config_fingerprint(_man(10, "65536"))["runtime"][KEY] == "65536"
    assert KEY not in (P.config_fingerprint(_man(9)).get("runtime") or {})


# --------------------------------------------------------------------------- resolution
def test_registry_fallback_absent_key_is_off_and_an_int_is_its_canonical_string(tmp_path):
    assert _resolve(tmp_path) == {KEY: "off", KEY + "_source": "registry"}
    assert _resolve(tmp_path, 65536) == {KEY: "65536", KEY + "_source": "registry"}


def test_the_live_worker_flag_is_the_serving_truth(tmp_path):
    argv = _WORKER + ["--tq4-exact-verify-below", "65536"]
    assert _resolve(tmp_path, 65536, argv) == {KEY: "65536", KEY + "_source": "worker"}
    assert _resolve(tmp_path, "absent", _WORKER) == {KEY: "off", KEY + "_source": "worker"}


@pytest.mark.parametrize("reg,argv_extra", [
    (65536, []),                                            # registry says V_T, the worker serves V
    ("absent", ["--tq4-exact-verify-below", "65536"]),      # registry says V, the worker serves V_T
    (65536, ["--tq4-exact-verify-below", "131072"]),        # different T
])
def test_a_registry_worker_disagreement_refuses(tmp_path, reg, argv_extra):
    with pytest.raises(P.ServingStateError):
        _resolve(tmp_path, reg, _WORKER + argv_extra)


@pytest.mark.parametrize("bad", [True, 0, -1, 65536.0, "65536", "off"])   # null: mlx-serve refuses it at load
def test_a_malformed_registry_value_refuses(tmp_path, bad):
    with pytest.raises(P.ServingStateError):
        _resolve(tmp_path, bad)


def test_the_runtime_block_carries_the_control_and_a_caller_cannot_override_it(tmp_path, monkeypatch):
    reg = _registry(tmp_path, 65536)
    monkeypatch.setattr(P, "_worker_for", lambda entry, lookup, doc: None)   # no host process walk (L4)
    monkeypatch.setattr(P, "registry_draft", lambda model, registry_path=None: {"draft_kind": "mtp",
                                                                              "draft_source": "test"})
    monkeypatch.setattr(P, "apc_state", lambda: {"apc_enabled": "0", "source": "test"})
    monkeypatch.setattr(P, "session_retention_state", lambda: {"session_retain_prompt_end": "on",
                                                              "session_retain_source": "test"})
    block = P._runtime_block(model="modelX", registry_path=reg)
    assert block[KEY] == "65536" and block[KEY + "_source"] == "registry"
    with pytest.raises(P.ServingStateError):
        P._runtime_block(runtime={KEY: "off"}, model="modelX", registry_path=reg)


# --------------------------------------------------------------------------- the post-load check (cold read R3)
def test_the_post_load_check_refuses_a_threshold_that_changed_since_entry(tmp_path, monkeypatch):
    reg = _registry(tmp_path, 65536)
    monkeypatch.setattr(P, "_worker_for", lambda entry, lookup, doc: None)   # no host process walk (L4)
    entry = P.assert_serving_state("modelX", reg)
    assert entry[KEY] == "65536"
    assert P.assert_serving_state("modelX", reg, expect=entry)[KEY] == "65536"
    with pytest.raises(P.ServingStateError):
        P.assert_serving_state("modelX", reg, expect=dict(entry, **{KEY: "off"}))
