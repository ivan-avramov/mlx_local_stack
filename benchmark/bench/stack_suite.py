"""Run the stack gate's pytest suite and verify its coverage before publishing JUnit."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

import pytest


WORKERS_ENV = "MLX_STACK_GATE_WORKERS"
PARALLEL_LOCK_ENV = "MLX_STACK_GATE_PARALLEL_LOCK"
MAX_WORKERS = 4
PYTEST_ARGS = ("-q", "-p", "no:cacheprovider")
TESTS = "bench/tests/"
# Golden and stage-3 replays read frozen artifacts and local Git objects and write to pytest temp dirs.
# The p613s2 rules read per-test mock worlds, with substantial headroom in the local Git hang ceiling.
# Seeded simulations use private temp outputs and have no elapsed-time assertions. The B7 CLI
# uses 120 s help and 3000 s report hang ceilings; its slowest baseline case took 54.595 s.
CPU_FILES = (
    "bench/tests/test_m76_b4b2_impl_golden.py",
    "bench/tests/test_m76_b7_impl_sim.py",
    "bench/tests/test_m76_b7_fe_sim.py",
    "bench/tests/s31d_frozen/test_stage3_unchanged.py",
    "bench/tests/p613s2/test_p613s2_verify_rules.py",
    "bench/tests/test_m76_b7_1_fe_fix_plan.py",
)


class SuiteError(RuntimeError):
    pass


def fast_cores():
    if sys.platform != "darwin":
        return None
    try:
        result = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "hw.perflevel0.physicalcpu"],
            capture_output=True, text=True, check=True,
        )
        count = int(result.stdout)
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None
    return count if count > 0 else None


def worker_budget(cores, override):
    if override is None:
        return 2 if cores is not None and cores >= 2 else 1
    if not re.fullmatch(r"[1-9][0-9]*", override):
        raise SuiteError(f"{WORKERS_ENV} must be a positive integer")
    limit = min(MAX_WORKERS, cores or 1)
    if len(override) > 1 or int(override) > limit:
        raise SuiteError(f"{WORKERS_ENV} exceeds the worker limit of {limit} for this host")
    return int(override)


def pytest_addoption(parser):
    parser.addoption("--stack-gate-manifest", type=Path)


def pytest_configure(config):
    destination = config.getoption("stack_gate_manifest")
    if destination is None:
        return
    if hasattr(config, "workerinput"):
        worker = config.workerinput["workerid"]
        destination = destination.with_suffix(f".{worker}.json")
        tmp = destination.parent / "parallel-tmp" / worker
        tmp.mkdir()
        # Plugins may already have resolved the default tempfile location.
        os.environ["TMPDIR"] = tempfile.tempdir = str(tmp)
    config.pluginmanager.register(Coverage(destination))


class Coverage:
    """Record local collection and reports. The xdist controller also sees forwarded reports."""

    def __init__(self, destination):
        self.destination = destination
        self.selected = None
        self.collection_skips = []
        self.collection_errors = []
        self.reports = []
        self.workers = []
        self.worker_errors = []
        self.exitstatus = None

    @pytest.hookimpl(trylast=True)
    def pytest_collection_finish(self, session):
        self.selected = [item.nodeid for item in session.items]

    def pytest_collectreport(self, report):
        if report.skipped:
            self.collection_skips.append([report.nodeid, str(report.longrepr)])
        if report.failed:
            self.collection_errors.append(report.nodeid)

    def pytest_runtest_logreport(self, report):
        self.reports.append(dict(nodeid=report.nodeid, phase=report.when, outcome=report.outcome,
                                 xfail=getattr(report, "wasxfail", None),
                                 skip_reason=str(report.longrepr) if report.skipped else None))

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        self.workers.append(node.gateway.id)
        if error is not None:
            self.worker_errors.append(node.gateway.id)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session):
        result = yield
        self.exitstatus = int(session.exitstatus)
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_unconfigure(self, config):
        result = yield
        if self.exitstatus is not None:
            doc = dict(rootdir=str(config.rootpath), config_file=str(config.inipath),
                       selected=self.selected, reports=self.reports, collection_skips=self.collection_skips,
                       collection_errors=self.collection_errors, exitstatus=self.exitstatus,
                       workers=self.workers, worker_errors=self.worker_errors)
            self.destination.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        return result


def _install_parallel_packages(evidence):
    env = os.environ.copy()
    lock_value = env.pop(PARALLEL_LOCK_ENV, None)
    if lock_value is None:
        return None
    lock = Path(lock_value)
    if not lock.is_absolute() or not lock.is_file():
        raise SuiteError(f"{PARALLEL_LOCK_ENV} must name an existing absolute lockfile")

    target = evidence / "parallel-packages"
    log_path = evidence / "parallel-install.log"
    argv = ["uv", "pip", "install", "--python", sys.executable, "--target", str(target), "--no-deps", "-r", str(lock)]
    with log_path.open("w", encoding="utf-8") as log:
        try:
            result = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            log.write(f"{exc}\n")
            raise SuiteError(f"parallel dependency installer could not start: {exc} (see {log_path})") from exc
    if result.returncode:
        raise SuiteError(f"parallel dependency installer exited with status {result.returncode} (see {log_path})")
    return target


def _run_phase(name, evidence, targets, options, *, parallel_packages=None):
    manifest = evidence / f"{name}.json"
    junit = evidence / f"{name}.xml"
    env = os.environ.copy()
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", PARALLEL_LOCK_ENV):
        env.pop(key, None)
    if name == "parallel":
        if parallel_packages is not None:
            inherited_path = env.get("PYTHONPATH")
            env["PYTHONPATH"] = str(parallel_packages) + (os.pathsep + inherited_path if inherited_path else "")
        tmp = evidence / "parallel-tmp"
        (tmp / "controller").mkdir(parents=True)
        env["TMPDIR"] = str(tmp / "controller")
        ceiling = env.get("GIT_CEILING_DIRECTORIES")
        env["GIT_CEILING_DIRECTORIES"] = str(evidence) + (os.pathsep + ceiling if ceiling is not None else "")
    argv = [sys.executable, "-m", "pytest", *PYTEST_ARGS, "-p", "bench.stack_suite",
            f"--stack-gate-manifest={manifest}", f"--junitxml={junit}", *options, *targets]
    print(f"[stack_suite] {name}", flush=True)
    # xdist tears down its worker gateways before the pytest controller exits.
    return subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT).returncode


def _read_manifest(path, statuses, canonical=None):
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc["exitstatus"] not in statuses or doc["collection_errors"] or doc["worker_errors"]:
        raise SuiteError(f"{path.name}: failed collection, worker, or pytest cleanup")
    if canonical is not None and (doc["rootdir"], doc["config_file"]) != (canonical["rootdir"], canonical["config_file"]):
        raise SuiteError(f"{path.name}: pytest root or config changed")
    return doc


def _check_counts(expected, observed, label):
    want = Counter(expected)
    got = Counter(observed)
    if want != got:
        missing = list((want - got).elements())[:3]
        extra = list((got - want).elements())[:3]
        raise SuiteError(f"{label}: missing {missing!r}, unexpected or duplicated {extra!r}")


def _check_collection(doc, selected, skips, label):
    _check_counts(selected, doc["selected"], f"{label} selected IDs")
    _check_counts(map(tuple, skips), map(tuple, doc["collection_skips"]), f"{label} collection skips")


def _executions(reports, selected, label):
    by_id = defaultdict(list)
    for report in reports:
        by_id[report["nodeid"]].append(report)
    _check_counts(selected, by_id.keys(), f"{label} executed IDs")
    for nodeid, phases in by_id.items():
        expected = ["setup", "call", "teardown"] if phases[0]["outcome"] == "passed" else ["setup", "teardown"]
        if ([report["phase"] for report in phases] != expected
                or any(report["outcome"] not in ("passed", "skipped") for report in phases)):
            raise SuiteError(f"{label}: incomplete, duplicate, or failed execution for {nodeid}")
    return by_id


def _junit_id(nodeid):
    # Use pytest's own JUnit spelling, including parametrized names.
    from _pytest.junitxml import bin_xml_escape, mangle_test_address

    *prefix, name = mangle_test_address(nodeid)
    return ".".join(prefix), bin_xml_escape(name)


def _read_junit(path, by_id, skips, *, distributed=False):
    root = ET.parse(path).getroot()
    if root.tag != "testsuites" or len(root) != 1 or root[0].tag != "testsuite":
        raise SuiteError(f"{path.name}: incomplete pytest JUnit")
    suite = root[0]
    collection_cases = []
    test_cases = []
    observed = []
    for case in suite.findall("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            raise SuiteError(f"{path.name}: JUnit contains a failure or error")
        key = case.get("classname"), case.get("name")
        skipped = case.findall("skipped")
        if any(node.get("message") == "collection skipped" and node.get("type") is None for node in skipped):
            collection_cases.append(key)
        else:
            test_cases.append(case)
            observed.append((key, tuple(sorted(node.get("type", "") for node in skipped))))
    expected = []
    for nodeid, phases in by_id.items():
        types = ["pytest.xfail" if report["xfail"] is not None else "pytest.skip"
                 for report in phases if report["outcome"] == "skipped"]
        expected.append((_junit_id(nodeid), tuple(sorted(types))))
    _check_counts(expected, observed, f"{path.name} per-test JUnit outcomes")
    expected_skips = [_junit_id(nodeid) for nodeid, _reason in skips]
    if distributed:
        # Worker manifests carry the authoritative skips. The controller can coalesce their reports.
        if set(collection_cases) - set(expected_skips):
            raise SuiteError(f"{path.name}: unexpected collection skip in distributed JUnit")
    else:
        _check_counts(expected_skips, collection_cases, f"{path.name} JUnit collection skips")
    return suite, test_cases


def _verify_phase(name, evidence, rc, selected, skips, canonical, workers=0):
    statuses = (0,) if selected else (0, 5)
    if rc not in statuses:
        raise SuiteError(f"{name}: pytest exited with status {rc}")
    doc = _read_manifest(evidence / f"{name}.json", statuses, canonical)
    if workers:
        expected_workers = [f"gw{i}" for i in range(workers)]
        _check_counts(expected_workers, doc["workers"], "xdist workers that shut down")
        worker_reports = []
        file_workers = {}
        for worker in expected_workers:
            entry = _read_manifest(evidence / f"{name}.{worker}.json", statuses, canonical)
            _check_collection(entry, selected, skips, worker)
            for report in entry["reports"]:
                file = report["nodeid"].partition("::")[0]
                if file_workers.setdefault(file, worker) != worker:
                    raise SuiteError(f"{name}: xdist split {file} across workers")
            worker_reports.extend(entry["reports"])
        # xdist serializes longrepr for transport. Check the report identities and outcomes.
        fields = ("nodeid", "phase", "outcome", "xfail")
        _check_counts([tuple(r[k] for k in fields) for r in worker_reports],
                      [tuple(r[k] for k in fields) for r in doc["reports"]], "xdist forwarded reports")
    else:
        _check_collection(doc, selected, skips, name)
    executed = _executions(doc["reports"], selected, name)
    suite, cases = _read_junit(evidence / f"{name}.xml", executed, skips, distributed=bool(workers))
    return doc, suite, cases


def _merge_junit(destination, suites, cases):
    root = ET.Element("testsuites")
    attributes = suites[-1].attrib.copy()
    attributes.update(tests=str(len(cases)), skipped=str(sum(case.find("skipped") is not None for case in cases)),
                      errors="0", failures="0", time=f"{sum(float(s.get('time', 0)) for s in suites):.3f}")
    suite = ET.SubElement(root, "testsuite", attributes)
    for source in suites:
        suite.extend(source.findall("properties"))
    suite.extend(cases)
    ET.ElementTree(root).write(destination, encoding="utf-8", xml_declaration=True)


def _qualify(evidence, junit, budget, summary):
    serial_options = ["-p", "no:xdist"]
    rc = _run_phase("canonical", evidence, [TESTS], [*serial_options, "--collect-only"])
    if rc != 0:
        raise SuiteError(f"canonical collection: pytest exited with status {rc}")
    canonical = _read_manifest(evidence / "canonical.json", (0,))
    selected, skips = canonical["selected"], canonical["collection_skips"]
    if (not selected or len(set(selected)) != len(selected) or canonical["reports"]
            or len({nodeid for nodeid, _reason in skips}) != len(skips)):
        raise SuiteError("canonical collection is empty, duplicated, or contains executions")
    collect_xml, _ = _read_junit(evidence / "canonical.xml", {}, skips)

    cases, suites, reports = [], [], []
    if budget > 1:
        rootdir = Path(canonical["rootdir"])
        paths = {Path(file).resolve(strict=True).relative_to(rootdir).as_posix() for file in CPU_FILES}
        parallel_ids = [nodeid for nodeid in selected if nodeid.partition("::")[0] in paths]
        parallel_skips = [skip for skip in skips if skip[0] in paths]
        collected_files = {nodeid.partition("::")[0] for nodeid in parallel_ids} | {skip[0] for skip in parallel_skips}
        if collected_files != paths:
            raise SuiteError("canonical collection did not cover each audited file")
        parallel_packages = _install_parallel_packages(evidence)
        summary["xdist_workers"] = None
        parallel_options = ["-n", str(budget), "--dist=loadfile", "--max-worker-restart=0",
                            f"--basetemp={evidence / 'parallel-pytest-tmp'}"]
        rc = _run_phase("parallel", evidence, CPU_FILES, parallel_options, parallel_packages=parallel_packages)
        # Capture the observed worker count even when a worker failed after starting.
        controller = evidence / "parallel.json"
        if controller.is_file():
            summary["xdist_workers"] = len(set(json.loads(controller.read_text(encoding="utf-8"))["workers"]))
        doc, suite, cases = _verify_phase("parallel", evidence, rc, parallel_ids, parallel_skips, canonical, budget)
        suites.append(suite)
        reports.extend(doc["reports"])
        selected = [nodeid for nodeid in selected if nodeid.partition("::")[0] not in paths]
        skips = [skip for skip in skips if skip[0] not in paths]
        serial_options.extend(f"--ignore={file}" for file in CPU_FILES)

    rc = _run_phase("serial", evidence, [TESTS], serial_options)
    doc, suite, serial_cases = _verify_phase("serial", evidence, rc, selected, skips, canonical)
    reports.extend(doc["reports"])
    executed = _executions(reports, canonical["selected"], "combined suite")
    final_xml = evidence / "merged.xml"
    if budget == 1:
        shutil.copyfile(evidence / "serial.xml", final_xml)
    else:
        suites.append(suite)
        _merge_junit(final_xml, suites, cases + serial_cases + collect_xml.findall("testcase"))
    _read_junit(final_xml, executed, canonical["collection_skips"])
    merged = dict(summary, selected=canonical["selected"], collection_skips=canonical["collection_skips"],
                  reports=reports, cleanup="complete")
    (evidence / "merged.json").write_text(json.dumps(merged, indent=1) + "\n", encoding="utf-8")
    # Publish the validated JUnit last. Keep the copy in evidence for qualification.
    pending = evidence / "publish.xml"
    shutil.copyfile(final_xml, pending)
    pending.replace(junit)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if (len(args) != 5 or tuple(args[:3]) != PYTEST_ARGS or args[-1] != TESTS
            or not args[3].startswith("--junitxml=") or not args[3].split("=", 1)[1]):
        print(f"usage: python -m bench.stack_suite {' '.join(PYTEST_ARGS)} --junitxml=PATH {TESTS}")
        return 2
    junit = Path(args[3].split("=", 1)[1]).resolve()
    evidence = junit.with_suffix(".stack-suite")
    cores = fast_cores()
    summary = dict(mode="refused", fast_physical_cores=cores, worker_budget=None, xdist_workers=0)
    try:
        budget = worker_budget(cores, os.environ.get(WORKERS_ENV))
        summary.update(mode="parallel" if budget > 1 else "serial", worker_budget=budget)
        if junit.exists():
            raise SuiteError("the official JUnit path already exists")
        evidence.mkdir()
        _qualify(evidence, junit, budget, summary)
    except (SuiteError, OSError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        print(f"[stack_suite] FAIL: {exc}", flush=True)
        return 1
    finally:
        print("[stack_suite] " + json.dumps(summary), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
