"""C432 §Design 4 and AC4: every fence trips on a planted violation in an (wrongly) approved parallel module, and only on that."""

import pytest

from bench.tests.c432_frozen import toy

NAMES = {name: f"fence/test_v_{name}.py" for name in toy.VIOLATIONS}
TEST_NAME = {"docker_socket": "test_reach_the_docker_daemon", "ps_child": "test_ps", "ps_via_shell": "test_ps_sh",
             "ps_grandchild": "test_ps_grandchild", "lsof_child": "test_lsof", "pgrep_child": "test_pgrep",
             "fixed_port_bind": "test_bind_fixed_port", "real_workdir_write": "test_write_real_workdir",
             "real_workdir_read": "test_read_real_workdir"}
CONTROLS = "fence/test_ok_controls.py"
SERIAL_NEIGHBOUR = "fence/test_serial_neighbour.py"


@pytest.fixture(scope="module")
def fenced(tmp_path_factory):
    scheduler = toy.scheduler_path(tmp_path_factory)
    daemon = toy.FakeDocker()
    root = tmp_path_factory.mktemp("c432-fences")
    files = {rel: toy.VIOLATIONS[name] for name, rel in NAMES.items()}
    files[CONTROLS] = toy.FENCE_CONTROLS
    files[SERIAL_NEIGHBOUR] = toy.CLEAN
    files["fence/__init__.py"] = ""
    bench = toy.make_tree(root, files)
    toy.approve(bench, *NAMES.values(), CONTROLS)          # the planted violations are approved by mistake
    res = toy.run_gate(bench, 3, scheduler=scheduler, daemon=daemon)
    rows = toy.items(root)
    yield dict(res=res, rows=rows, root=root)
    daemon.close()


def test_the_fenced_run_is_a_fail_and_still_publishes_its_junit(fenced):
    """[new] Design 4: a fence hit fails the test (the gate's verdict is FAIL); the JUnit reports it like any failure."""
    assert fenced["res"].rc != 0
    assert fenced["res"].junit.is_file(), fenced["res"].out[-1500:]


_GONE = pytest.mark.skip(reason="RETIRED (C443): fence removed (PATH refusal shims / socket bind guard / real-workdir fence); only the "
                                "refusing DOCKER_HOST worker setup remains")


@pytest.mark.parametrize("violation", [pytest.param(v, marks=_GONE) if v != "docker_socket" else v for v in NAMES])
def test_each_fence_fails_its_planted_violation(fenced, violation):
    """[new] AC4: Docker socket, `ps` / `lsof` / `pgrep` via a child, grandchild or shell, fixed-port bind, real STACK_WORKDIR
    write and read each fail the violating test."""
    bad = {name for _cls, name in toy.failing(fenced["res"].junit)}
    assert TEST_NAME[violation] in bad
    assert toy.lane_of(fenced["rows"], NAMES[violation].split("/")[-1]) == {"parallel"}


def test_fences_do_not_trip_ordinary_parallel_work(fenced):
    """[new] Design 4: a private STACK_WORKDIR write, an ephemeral-port bind and harmless children pass under the fences."""
    bad = {name for _cls, name in toy.failing(fenced["res"].junit)}
    assert not bad & {"test_private_workdir_is_writable", "test_ephemeral_port_is_allowed", "test_children_run"}
    assert toy.lane_of(fenced["rows"], "test_ok_controls.py") == {"parallel"}


@_GONE
def test_only_the_planted_violations_fail_and_the_serial_lane_still_runs_to_completion(fenced):
    """[new] Design 1: test failures are outcomes, not aborts; the serial lane runs after a failing parallel lane."""
    bad = {name for _cls, name in toy.failing(fenced["res"].junit)}
    assert bad == set(TEST_NAME.values())
    assert toy.lane_of(fenced["rows"], "test_serial_neighbour.py") == {"serial"}
    # node ids are relative to pytest's rootdir (the toy root), so match the module by its path suffix
    assert len([r for r in fenced["rows"] if toy.file_of(r["node"]).endswith("fence/test_serial_neighbour.py")]) == 7


@_GONE
def test_a_blocked_real_workdir_write_leaves_the_real_directory_untouched(fenced):
    """[new] AC4: the write under the real STACK_WORKDIR did not land."""
    assert not (fenced["root"] / "work" / "planted.txt").exists()
