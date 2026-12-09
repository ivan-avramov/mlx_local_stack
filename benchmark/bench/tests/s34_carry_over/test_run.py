"""S34-P8 `run` (spec v1.2 Interfaces, bullet 2; Constraints 'Each arm, at entry and exit').

Seams: real git worktrees; fake psutil / lsof / pmset facts (what `bench.provenance` reads); fake router + worker HTTP.
Every refusal test is a NEGATIVE with a passing sibling (`test_run_happy_path...` uses the same world builder), and each asserts
the specific refusal: rc 2, `REFUSED:` in the output, no `usage:` (an argument error is not a refusal), and no output file.

Classes: [positive-control]; [router-refusal] router-side, observable before any request: ZERO requests sent (spec: the router's
APC environment is 'checked before any request'); [worker-refusal] the worker exists only after the on-demand warm-up, so at
most that one request was sent and nothing is written; [transport] rc 1; [exit-check]; [P6] [P8] [APC-prefix] fix-round-1 items.
"""
import json
from pathlib import Path

import pytest

from bench.tests.s34_carry_over import support as S


def _refused(r):
    assert r.rc == 2, f"rc {r.rc}:\n{r.out[-1200:]}"
    assert "REFUSED:" in r.out, r.out[-1200:]
    assert "usage:" not in r.out, "rc 2 came from argument parsing, not from an arm check"


def _router_refusal(w, r, out):
    _refused(r)
    assert w.posts == [], f"a router-side refusal still sent {len(w.posts)} request(s)"
    assert not out.exists(), "a refused run wrote its output"


def _worker_refusal(w, r, out):
    _refused(r)
    assert len(w.posts) <= 1, f"{len(w.posts)} requests were sent: only the on-demand warm-up may precede a worker-side refusal"
    assert not out.exists(), "a refused run wrote its output"


# ---------------------------------------------------------------------------------------------------- positive controls
def test_run_happy_path_both_phases_sends_the_frozen_bodies_in_order_and_records_every_answer(frozen, make_world, tmp_path):
    """[positive-control][contract] spec Interfaces/run: phases accumulate in one arm file; every request is sent in order to
    :8000; the decoded text, finish reason and token ids of each answer are recorded. The sent bodies are, in order, the frozen
    bodies of that phase (after its warm-up); the answers appear in the output."""
    w = make_world("old")
    out = tmp_path / "old.json"
    sent = {}
    for ph in S.PHASES:
        before = len(w.posts)
        r = S.run_phase(w, frozen, out, ph)
        assert r.rc == 0, r.out[-1500:]
        assert out.exists()
        sent[ph] = [p["body"] for p in w.posts[before:]]
    frozen_bodies = S.frozen_order(frozen)
    # warm-up bodies ("Say OK.") open each phase; the rest are the frozen bodies, in frozen order
    for ph in S.PHASES:
        assert S.user_chars(sent[ph][0]) < 20, "the phase does not open with its warm-up"
    all_sent = sent["max1"][1:] + sent["max2"][1:]
    assert all_sent == [b for b in frozen_bodies if not (S.user_chars(b) < 20)], "sent bodies differ from the frozen bodies / order"
    doc = json.loads(out.read_text())
    strings = list(S.strings_in(doc))
    for p in w.posts:
        ans = w.respond(p["body"])
        if ans["tool_call"]:
            continue
        assert any(ans["text"] in s for s in strings), "a decoded text is not recorded"
        assert ans["finish"] in strings


def test_run_reads_the_worker_counters_and_only_the_two_endpoints(frozen, make_world, tmp_path):
    """[positive-control] the instrument talks to the router chat endpoint and the worker /health only (any other connection fails
    `S.cli` as HERMETIC-GUARD)."""
    w = make_world("old")
    r = S.run_phase(w, frozen, tmp_path / "old.json", "max1")
    assert r.rc == 0, r.out[-800:]


def test_run_phase_is_required_and_validated(frozen, make_world, tmp_path):
    """[contract] spec v1.2: `--phase max1|max2`. A phase outside the set is an argument error and nothing is sent."""
    w = make_world("old")
    r = S.cli(["run", "--requests", frozen, "--arm-worktree", w.worktree, "--registry", w.registry, "--phase", "max3",
               "--out", tmp_path / "o.json"], w)
    assert r.rc == 2 and "usage:" in r.out and w.posts == []


def test_run_refuses_a_phase_already_recorded(frozen, make_world, tmp_path):
    """[refusal] phases accumulate in one file but never overwrite: the same phase twice is REFUSED and the file is intact."""
    w = make_world("old")
    out = tmp_path / "old.json"
    assert S.run_phase(w, frozen, out, "max1").rc == 0
    before = out.read_bytes()
    n = len(w.posts)
    r = S.run_phase(w, frozen, out, "max1")
    _refused(r)
    assert out.read_bytes() == before and len(w.posts) == n


def test_run_refuses_an_out_that_is_not_an_arm_file(frozen, make_world, tmp_path):
    """[refusal] evidence is never overwritten: an unrelated existing out is REFUSED and left intact."""
    w = make_world("old")
    out = tmp_path / "old.json"
    out.write_text('{"precious": true}')
    r = S.run_phase(w, frozen, out, "max1")
    _refused(r)
    assert out.read_text() == '{"precious": true}' and w.posts == []


# ---------------------------------------------------------------------------------------------------- router-side, zero traffic
def _other_registry_same_bytes(w, tmp_path):
    twin = tmp_path / "twin"
    twin.mkdir()
    (twin / "main_models.yaml").write_text(w.registry_text)
    w.router_config = str(twin / "main_models.yaml")


def _other_registry_other_bytes(w, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "main_models.yaml").write_text(w.registry_text + "\n# another arm\n")
    w.router_config = str(other / "main_models.yaml")


def _not_mlx_serve(w, tmp_path):
    w.router_argv = ["/usr/bin/python3", "-m", "http.server", "8000"]


def _no_listener(w, tmp_path):
    w.router_listeners = []


def _two_listeners(w, tmp_path):
    w.router_listeners = [w.router_pid, 9999]
    w.extra_procs["9999"] = {"argv": ["/usr/bin/python3", "-m", "http.server"], "cwd": "/", "env": {}, "ppid": 1}


def _router_session_max_wrong(w, tmp_path):
    w.router_session_max = "8"


def _router_cwd_elsewhere(w, tmp_path):
    w.router_cwd = str(tmp_path)


ROUTER_MUTATIONS = [_other_registry_same_bytes, _other_registry_other_bytes, _not_mlx_serve, _no_listener, _two_listeners]
P6_MUTATIONS = [_router_session_max_wrong, _router_cwd_elsewhere]


@pytest.mark.parametrize("mutate", ROUTER_MUTATIONS, ids=lambda f: f.__name__.lstrip("_"))
def test_run_refuses_a_wrong_router_before_any_request(mutate, frozen, make_world, tmp_path):
    """[router-refusal] spec: ':8000 owned by that worktree's router (config path + sha256 = its main_models.yaml)'. A router that
    is not mlx-serve, serves another arm's registry (same bytes at another path, or other bytes), is absent, or is ambiguous is
    REFUSED with no request sent: a request must never reach the wrong arm."""
    w = make_world("old")
    mutate(w, tmp_path)
    w.write_facts()
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_run_refuses_a_registry_that_is_not_the_arm_worktrees_before_any_request(frozen, make_world, tmp_path):
    """[router-refusal] `--registry` must be the arm worktree's main_models.yaml (a mismatch is how a request goes to the wrong arm)."""
    w = make_world("old")
    twin = tmp_path / "twin"
    twin.mkdir()
    (twin / "main_models.yaml").write_text(w.registry_text)
    out = tmp_path / "old.json"
    r = S.cli(["run", "--requests", frozen, "--arm-worktree", w.worktree, "--registry", twin / "main_models.yaml", "--phase", "max1",
               "--out", out], w)
    _router_refusal(w, r, out)


@pytest.mark.parametrize("mutate", P6_MUTATIONS, ids=lambda f: f.__name__.lstrip("_"))
def test_run_refuses_a_router_with_the_wrong_session_max_or_cwd_before_any_request_P6(mutate, frozen, make_world, tmp_path):
    """[router-refusal][P6] the router's session-max setting and its cwd are observable before any request, so a router running
    the wrong phase setting, or another worktree, is refused with zero requests (fix round 1)."""
    w = make_world("old")
    mutate(w, tmp_path)
    w.write_facts()
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


APC_VARS = [("APC_ENABLED", "1"), ("APC_NUM_BLOCKS", "2048"), ("APC_DISK_ENABLED", "1"), ("MLX_VLM_SERIAL_TEXT_APC", "1"),
            ("MLX_VLM_SERIAL_TEXT_APC_BEFORE_USER", "1")]


@pytest.mark.parametrize("name,value", APC_VARS, ids=[n for n, _ in APC_VARS])
def test_run_refuses_any_apc_variable_in_the_router_environment_before_any_request(name, value, frozen, make_world, tmp_path):
    """[router-refusal][APC-prefix] spec v1.2: every APC variable (any `APC_*`, any `*SERIAL_TEXT_APC*`) is absent from the router
    environment, 'checked before any request'. Names beyond the two origin opt-ins (`APC_DISK_ENABLED`,
    `MLX_VLM_SERIAL_TEXT_APC_BEFORE_USER`, `APC_NUM_BLOCKS`) must refuse too."""
    w = make_world("old")
    w.router_env_extra[name] = value
    w.write_facts()
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_run_refuses_power_that_is_not_140_w_ac_before_any_request(frozen, make_world, tmp_path):
    """[router-refusal] spec: 'quiet box, 140 W AC'. A 65 W charger is refused with no request."""
    w = make_world("old")
    w.power = {**w.power, "wattage": 65}
    w.write_facts()
    out = tmp_path / "old.json"
    _router_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_run_refuses_an_arm_worktree_without_the_counter_reader_before_any_request_P8(frozen, make_world, tmp_path):
    """[router-refusal][P8] spec: 'the m72_13_served_smoke reader present on both arms (preflight)'. An arm worktree that does not
    carry benchmark/spikes/m72_13_served_smoke.py is REFUSED before any request, naming the reader."""
    w = make_world("old", with_reader=False)
    out = tmp_path / "old.json"
    r = S.run_phase(w, frozen, out, "max1")
    _router_refusal(w, r, out)
    assert "m72_13" in r.out, f"the refusal does not name the missing counter reader:\n{r.out[-600:]}"


# ---------------------------------------------------------------------------------------------------- worker-side, after the warm-up
@pytest.mark.parametrize("flag", ["--tq4-attention", "--attention-policy", "--mtp-verify-scan", "--lazy-prompt-embeddings",
                                  "--cache-session-shrink"])
def test_run_refuses_a_worker_missing_a_structural_flag(flag, frozen, make_world, tmp_path):
    """[worker-refusal] spec: worker cmdline carries V's structural flags (`tq4_attention m72_v1`, `attention_policy`,
    `mtp_verify_scan`, `lazy_prompt_embeddings`, `cache_session_shrink`) as the registry."""
    w = make_world("old")
    w.worker_argv = S.worker_argv(w.registry_text, drop=(flag,))
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


WORKER_REPLACE = [("model", {"--model": "someone-else/model"}), ("draft_kind_suffix", {"--draft-kind": "suffix"}),
                  ("tq4_exact", {"--tq4-attention": "m72_exact"}), ("scan_per_query", {"--mtp-verify-scan": "per_query"}),
                  ("policy_auto", {"--attention-policy": "auto"}), ("shrink_off", {"--cache-session-shrink": "off"})]


@pytest.mark.parametrize("label,replace", WORKER_REPLACE, ids=[x for x, _ in WORKER_REPLACE])
def test_run_refuses_a_worker_serving_other_values_than_the_registry(label, replace, frozen, make_world, tmp_path):
    """[worker-refusal] spec: worker `--model` / `--draft-kind` and the structural flags 'as the registry'."""
    w = make_world("old")
    w.worker_argv = S.worker_argv(w.registry_text, replace=replace)
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_run_refuses_a_worker_with_the_predictor_off(frozen, make_world, tmp_path):
    """[worker-refusal] the registry ships MTP ON: a worker without `--draft-kind` (and its draft flags) is refused."""
    w = make_world("old")
    w.worker_argv = S.worker_argv(w.registry_text, drop=("--draft-kind", "--draft-model", "--mtp-verify-scan"))
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


@pytest.mark.parametrize("name,value", APC_VARS, ids=[n for n, _ in APC_VARS])
def test_run_refuses_any_apc_variable_in_the_worker_environment(name, value, frozen, make_world, tmp_path):
    """[worker-refusal][APC-prefix] spec v1.2: absent from the worker environment too (the worker exists only after the warm-up)."""
    w = make_world("old")
    w.worker_env_extra[name] = value
    w.write_facts()
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_run_refuses_when_health_is_not_200(frozen, make_world, tmp_path):
    """[worker-refusal] spec: '/health 200 after the warm-up'. A router answering 503 is refused."""
    w = make_world("old")
    w.health_status = 503
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_run_refuses_zero_tq4_route_counters(frozen, make_world, tmp_path):
    """[worker-refusal] spec: 'TQ4-route ... counters positive'. A worker whose TQ4 route counters stay at zero is refused."""
    w = make_world("old")
    w.zero_tq4 = True
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


def test_run_refuses_zero_mtp_counters(frozen, make_world, tmp_path):
    """[worker-refusal] spec: 'MTP counters positive'. Responses reporting no drafted tokens are refused."""
    w = make_world("old")
    w.zero_mtp = True
    out = tmp_path / "old.json"
    _worker_refusal(w, S.run_phase(w, frozen, out, "max1"), out)


# ---------------------------------------------------------------------------------------------------- transport / exit
def test_run_transport_error_is_rc_1_and_never_a_partial_pass(frozen, make_world, tmp_path):
    """[transport] spec: 'transport error -> rc 1 (never a partial PASS)'. The router drops the connection on the 3rd request: rc 1,
    the transport failure reached (>= 3 requests), and no arm file at the declared out."""
    w = make_world("old")
    w.drop_at = 3
    out = tmp_path / "old.json"
    r = S.run_phase(w, frozen, out, "max1")
    assert len(w.posts) >= 3, "the run never reached the transport failure"
    assert r.rc == 1, f"rc {r.rc}:\n{r.out[-1200:]}"
    assert not out.exists(), "a transport failure left an arm file at the declared out"


def test_run_http_500_is_rc_1_and_never_a_partial_pass(frozen, make_world, tmp_path):
    """[transport] AGENTS 'HTTP/transport errors abort nonzero, never grade': an HTTP 500 on the 3rd request -> rc 1, no out."""
    w = make_world("old")
    w.http_error_at = 3
    out = tmp_path / "old.json"
    r = S.run_phase(w, frozen, out, "max1")
    assert len(w.posts) >= 3
    assert r.rc == 1, f"rc {r.rc}:\n{r.out[-1200:]}"
    assert not out.exists()


def test_run_exit_check_catches_a_router_replaced_during_the_run(frozen, make_world, tmp_path):
    """[exit-check] spec: 'Each arm, at entry and exit'. After the entry check passed, the router owner is replaced by a foreign
    process once traffic has started: REFUSED at exit (rc 2), and no arm file."""
    w = make_world("old")

    def swap(n):
        if n == 4:
            w.router_argv = ["/usr/bin/python3", "-m", "http.server", "8000"]
            w.write_facts()

    w.on_post = swap
    out = tmp_path / "old.json"
    r = S.run_phase(w, frozen, out, "max1")
    _refused(r)
    assert len(w.posts) >= 4, "the swap never happened: this would not be an exit-check test"
    assert not out.exists()


def test_run_exit_check_catches_a_worker_reloaded_during_the_run(frozen, make_world, tmp_path):
    """[exit-check] the worker pid changes mid-run (a reload): REFUSED at exit, no arm file."""
    w = make_world("old")

    def reload(n):
        if n == 4:
            w.worker_pid = 5555
            w.worker_listeners = [5555]
            w.write_facts()

    w.on_post = reload
    out = tmp_path / "old.json"
    r = S.run_phase(w, frozen, out, "max1")
    _refused(r)
    assert len(w.posts) >= 4 and not out.exists()
