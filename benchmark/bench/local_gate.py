"""P434 local pre-push gate (`docs/specs/p434-local-gate.md` v3.1) — GitHub Actions minutes are exhausted; nothing remote checks a
push, so every push of the stack, `../mlx-vlm` or `../mlx-serve` needs a PASS receipt from this gate for the exact commit.

  .venv-bench/bin/python -m bench.local_gate run --repo stack|mlx-vlm|mlx-serve [--sha <sha>]   # in a test window
  .venv-bench/bin/python -m bench.local_gate install-hooks                                    # bootstrap
  .venv-bench/bin/python -m bench.local_gate reference [--sha <sha>]   # C439 serial reference of a widened stack PASS
                                                                       # (`release` requires a matching one; weekly otherwise)
  (pre-push shim) … -m bench.local_gate check --repo-dir <top> <remote> <url>  < git's pre-push lines

`run` works in a disposable local CLONE at the exact sha (never the live tree, never a linked worktree), refuses while the box
is busy (any live `bench.p426_wave1` sequencer, a `chain_ops.BUSY` process, a :8000 listener), re-checks before every step,
holds `$STACK_WORKDIR/gate/RUNNING` while `run` / `release` work and refuses while `p426/SEQUENCER.lock` or `p426/LEG.lock` is held
(B2 spec 9, `bench.p426_locks`),
and writes `$STACK_WORKDIR/gate/<repo>-<sha>-<policy12>[-n].json` (exclusive create; a FAIL is kept,
with the failing step's full output `<receipt stem>.<step>.log` and the pytest JUnit `<receipt stem>.junit.xml` beside it — M75). `check` fetches
(`--prune`) the remote, requires a PASS receipt under the CURRENT policy digest for every pushed sha, scans every introduced
commit (added lines: PII + naming; message: naming), and for the stack requires PASS receipts for both gitlinks and their
reachability from the fork's `origin/main`. Threat model: accidental pushes only (§1).

M80 (`docs/specs/m80-gate-sibling-mlx-serve.md`): an mlx-vlm run's scratch is a per-run directory holding the fork clone
(`<run>/mlx-vlm`) and a sibling `<run>/mlx-serve` cloned from `../mlx-serve` at a pinned sha (`--mlx-serve-sha`, else the stack
HEAD's `src/mlx-serve` gitlink) with its own venv; the receipt records `paired`, and every test marked `requires_mlx_serve`
must have passed.
"""

import argparse
import ast
import collections
import dataclasses
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ZERO = "0" * 40
CANONICAL = {"stack": "ivan-avramov/mlx_local_stack", "mlx-vlm": "ivan-avramov/mlx-vlm", "mlx-serve": "ivan-avramov/mlx-serve"}
UPSTREAM_VLM = "https://github.com/Blaizzy/mlx-vlm.git"
MLX_VLM_ORIGIN_URLS = (
    f"git@github.com:{CANONICAL['mlx-vlm']}",
    f"git@github.com:{CANONICAL['mlx-vlm']}.git",
    f"https://github.com/{CANONICAL['mlx-vlm']}",
    f"https://github.com/{CANONICAL['mlx-vlm']}.git",
)
# P8: approved scanner finding fingerprints for the upstream sync through fd6404fb3261102600541127d59103dac65c2756.
MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS = {
    "08b7fd8765148a6a541839fec3a7bddce23f8587": "a799baffeff4d9a8fb30f7c3d0d797d3dc2ed040f95d8eed747d4c0261ad39a3",
    "09b95b17281a40611d23acb62b9a66a91d879d11": "635f16604040e94df262d33f8914f1a711abf8c094c8b30c6a9fad555d75285a",
    "1009b626859e09844446be1b8dc434dfb83719ff": "1da4c448f52c601474e514d8220b62e27075d33c5afa9107e5fafca495647886",
    "168a299d41755b8a3bf7a94610702e9bb4c01c09": "323c304e33ddbad85ab6663aef07576009e3522bb9ae3b4fc9dae53b44767d9e",
    "1c84b33d3ea9a0a015932fb13d55d450e3a256f2": "5ecf231915e26d306e96f1a6cf64f600015a8fafaa591826c3f5ba44fd3ba8b2",
    "24ec162ad92b70998e2f4b3b30bc229267944148": "0273389a3f14cf93e2b0e1a0e00bcfa44b759577a8277f022535452504c2c732",
    "25ead5d2c72f509c03ff570cae2041cbf54fa408": "21aca868b0bcde776bc58441f24495dd63c24e02e58d487e89a123d156135370",
    "2d8095467a1a72f7bc3d145abfd9e3a1466d988c": "e3bfa7b9d1ac48f327b054c095835f17cf16afe3de96488b4102e20ea19313d7",
    "2e52f924a204608c6177b19e5897766a6a0a424c": "a83707512f6190460485ea3339f35625d89c9ec60490a8b027f30936dd2d3f62",
    "3070dcc31948f48f9d8639b606af7bc019494fac": "dd5523332af1d8e05c34027e3866db2ed37236aa3cb270dbd258177ff1371558",
    "3ba1383d67006c3da9bd8e6590ab5777ff3e1fce": "bb84d19bbde1ca10e2e69510dafeab97d51a28fbc6a3d0e33a7ccb0a63e304b4",
    "3d461369b70c7fda4977154562fe247bdea057be": "689e865bc35d630e6a6649e068c55e2822d305ae3148ab0461e4cc6558ddb0b0",
    "3d58bac96aed22e2046ae71d03b7e43ce0578418": "4b069fc7ce456e8c8f4b7e6b55509c89a0b34f7fd03d6855056c8f13b79964d8",
    "4a991d7f8aaad61e5b7834eb86206f957074b660": "53388dff6c0d5afe534f6876840b7e79c6e3020b78570bea9a8b6ce68bfc57a2",
    "4feb2d9e30b2fef62b9c6630111ff2e590806724": "4cfe5af53c4ab7094e9cf1daf405b6fcea747d740d9bbbb0c326aa10f3ff4cef",
    "5061bd7f3848f720cb2ba8d0bc1a1a181d733359": "f16f1560add64cc19fd37ac0df1c65a840289146c1dd6de9f5f228072788d1f2",
    "5d65a184762bf1fe8decc2b9b6a4b9a100cffa0b": "027114a8ca7bb8d3b6ed1f44fd8efa5e57c34e830f509223774fdc37d1281b09",
    "626e3e7dae8812dab939c4837e192bd0be9f549f": "0e8bda7e25cc34b813d88bcf6f6db1a93f122b63ba585539410c1d86293cb7ae",
    "6b64f19713faeea64cba82d2878585074e5f6014": "736dc90f1b04218fb6e85a84b61c764f2be631aa4de6b8d8d3a3dc7dca834f82",
    "6dc15626a1c82e88df2198ce397a6aef3349c579": "b247f0bb2af9bdef130beb33fe6a06c815ffabc3673b2a8cd9d56a39fdcb89d9",
    "7b197478718fcb9d3b164523a4134b062b1ac62c": "20968bb0a4e5c42d05c654ba7d8cb5e2ae7676a0b5c9812e025943e1f9763d4c",
    "820b067c4276e39eeb1ce819510ef42d3c8f47e6": "168e97c00d2ad7a0df0e92db11cf1f443bcf6d96e971ebd824fddba9f39f4531",
    "89b0aebf083d88d1ada0d8fca79bc4a7abd2ed10": "7f3db265aceb249ccfb8f99966bc31f8ba2243b95241fb34504d22cab83d0913",
    "8b7c99094fa14c2b5a28fbf9f8d1fecb62ddf605": "8a76b516c01988ad5e28274fb98ab06ec892641a831bcf503e1b01e936a7d169",
    "9543e2f2ab51276d01da977aa93e8aa0503370b5": "a15a7d7d724725b111d88543ed69516c7c3e4aeab99634b4713b5f9e60372909",
    "9be4b98f6bbdbd5081901868e676dd766710a92e": "8205cfed38b99636fbcd78fc992d368f1cb93c50c2d98da0bd142c63326516bf",
    "9f76a9bfbb7093cfc54f3de55a8976d3756fcc3d": "5e25e68008824666c23d659e3e82e7a2cf557db3ac69784707a6dab1c93331ba",
    "a704c3b70816df4390232e6abae4f15311e118bc": "de8d613f70ba9127385545c6501175a38b4d6d51e7bf8c369885555b08302051",
    "a78e7ef60b431492209569d1e3452c62f20b6696": "173e26f6476e2816c81ecf5e5f10fb48206e01181676639d09f8cbb2530b3cf5",
    "b167017e17ae901538d498989db74a40912d6bd0": "4f6b2b6bac992f1b53128bba645a85ecb64ff28a9ca48a16f6e92d7a669a5383",
    "ba9259b9b0a19855c6f9cfb71c2bf12e8a332ed0": "c3f670facedd42b6e5db81e24f7aacacedd9049a865493dc2fee14ce583652f2",
    "bdc6bd733acfbb7a0916cfd38e7ed68536056b19": "0b03c430ef8de7f144f572e127a28c4a6fdafddddbfa15bda26faec9401d0784",
    "c0980db2182d57e7e76d05cbcba8d04a194e6b17": "1ee0ccaf74464d8bb7cb2b0327a18871a4fa3e4add44f2f322546db97b015647",
    "d3a16c344b9cb9311060fb189019a9582b202fdd": "d8527729c2f56cabf6ce630ed50f4e3be95bf9eefd692625be35eb5df54d3324",
    "dcdb3e81debe46f99e143abe37d6a2d977c89c3c": "73a6430cdb86590ca4b0970ac2d941fda3baa14397b1d7fefcbf1670b7b1b4fe",
    "e5fea63fe65a31d740fbf72911d468ce3ac9d832": "0236b05b4ae8d60963312ed619b229683adb8e240947020fad54e72a848dcdc8",
    "fb8a76b7e287d314bcf9621b2d0337c5ea7cb3b2": "9af84f3f1d1e275bb759169894a31aa3ba4723408698141bcf48fe6576ca5b9c",
    # C484: the upstream sync through v0.8.6 (aaa362c09f285bf832a013a4991c9e93d0587f09).
    "0461fe4c22d45c222b0cab956ad358cb55e04ce2": "8fc5c991a38e3a1ab52bf75e0445591c2c6e9fea5dbae16d588027c35505f338",
    "06f2e5c58aac23989f971854bdb700ac733e9dfc": "4f76b334657f46515d9257f2c0ec6bf1eb73e8ed4d19fe0f8002ae6e4be4d5f2",
    "0b074ab8cd56fa225feccf091392448561081edd": "44830bc17f0a2d21bf46a054a979cd3bc65106e1287b4005efbc2662ea2e61be",
    "1f3c3454488b1a6c00ebc1e2d83bdb92497282c5": "293e06029a01fddb7aee3f4936aec07b99a6ecba7e395e805150205a6df51579",
    "20801f90804b2d63eac53e685504a9badf924d38": "0c0ff3323a6061f6947e6418d6d93847c74d270fb73c429000f8441cb5e1ff0e",
    "38a6d811d28a00681bf021d21252c2e77e260833": "c815f9282d9c1c83b1371242645f698450dc66d03a5c16f3ca319e887d1a46ca",
    "4a59281a189a9c01ca8c4570436bbb8881829ff7": "bba03fa2e183e9167aaf60884e2c8a4cab8886c3ccdabcfae3a3f8cd2764f615",
    "4e44426e9265cc0fd0eda516a8abf97393e9e681": "4f15b57e6bd6ed0d4f75f61fa9b14c9ccd38a925218a664190742db81e3a5329",
    "68b45bb3143b187566697586c571caa54a0a52c5": "188eab2f3fab5cd6fecb7dfdfdc740d2e6250c4694bd4c3ddb8ab93d9a443ebd",
    "7073a62e8aef0905e583c79ced56c70bb18ebf75": "5e181406fdfd3c3e5ba6d8e0164e3a2b82a5a137d27afcbe950e70d7f7e439ec",
    "7ff7aa923531d96a40e059ca5c120e2d59dc8b07": "682827bc5d3427926a46d79784a424231042273942c82144ff2b7d6136cf8960",
    "860cad5cb5ca9986cb0032fc50c805d223e1cf9b": "19d47ea3ce93fc1a4fc43596d31213b58f49e4cb2aa4b04023a520db966bef5c",
    "86a43824160c2871c5cffa1c5586760dfa6fd729": "28ea0832b8f84c54bf8868df9012bdb442d713e628840149d6cf7c39c3e24b86",
    "8f41a4fc42acb55e4f6eb9251cdd3ade69661cd6": "a85003f6e6734ea3587c48ea97331bab0abc59004b9679c28d11e211d9f3f84d",
    "a2301acb35e488bb565178b3715c849bf7aa8b98": "aceac861c1424d199cf20e319d9b8eecb7edf5859de5f68e8bcd418d9e139daa",
    "b4accdb49b2887a091768151e5ee1d230ac29a2a": "bc18eb41bb5e66ec7337e942b7e9459106edba1054f03da6502a1f71684e0f69",
    "c5d28325547428fd7c202af0d65c2e61c8d386ea": "8b7bca5e4e414963bc7ac91f2d234c50d41d9d944929da6a47ef6535c0fa3321",
    "c8f608d13a37ce60ede55361431c615815c04fac": "ceda14d199bdedd45a0e27c2b8039d6dbb11cbc319945e853a0f13b40bde5afd",
    "d91816244e7abc2d081fa9389e4dc8f5e33749e9": "5a0bf594e796e1450de065b233379f33fdcd0c7354d10cff6c712f60435bb03d",
    "ebaf9a7232c3324b2331fdb6fd07b763e332f6dd": "e44531f70da42b89af41c87dbe6ec42beb37c85fc73a97da91042056535898e0",
    "f1d0ecf4b0368104c8c6e15e35a5cbedd4a555b4": "78c163ba3df468f2b0abcfa1ed84fef4f647fb8fce453925bcf07dfafc3107b8",
    # The upstream sync through d2fb697a2e (2026-12-30, 23 commits after v0.8.6): the lower-bound keyword of a random call in
    # upstream's own test, read as a model shorthand twice; no PII. Awaits the operator's ruling (open-questions C513).
    "89e59162ea40b4a400f1bc90759b374b43bc12e5": "274569d8bfb51d5cc033894a1aaf181ad8054bed0fadfa12b174537796e27da3",
}
# C470 / C477: approved scanner finding fingerprints for the fork's own commits (code false positives; records cite them, C420).
MLX_VLM_FORK_SCAN_EXCEPTIONS = {
    "274a5fe0c2944f1549af219836809e2eaeb8e627": "a5a398a3f4e923dae97a8e3c9d3f911fa35a20e23befdbfbaaf8c11b7c4f9170",
    "f98644e5668d8721523d43b23a997117f2eed024": "800c8c91bf01b63d9626b62eab60a76c09684697add93741ae98ea1d4b699082",
    "df2439f0bc85a304746d9cc0468272e358cfc307": "dd07ea7e0d93cc546f8040b9fbfb266911b1247d6658e3ad0f463bb48955ee4c",
    # C477: the R1 merge of m87/s1 onto 0.8.4 (its re-pinned allowlist line quotes upstream's sync annotation).
    "24bf78bd32bea5cf6897a38c7a7973e2427c3104": "0d1d70334bab70b425c8a8784a2abb1ee6fbf72e2b8c424ffd585e5683eee6ee",
    # C484: our own commits of the upstream sync through v0.8.6 (naming only, no PII).
    "7aae7987bfb3549d89d95a2bfeae8a1325c4c0f4": "f56778c177651540042034825570ea18d98e6a3676c32778cc33fd40201b24ee",
    "3f57bddf35941c19143fb7599690535cd1888858": "fa1906a18351d65c7e039ff9dac6ec81a1d969875e36a61a0ed2742a293640f2",
    "ac0df5cf8c7862c6c5b74d5456d99309467f5580": "dc103f970f1ae1493538a5ddaa951bcb2ca3d6bca6813738d5d68b11eec1b7a3",
    "b96f5430fc84e7b47a8d87dc5cfabe403383f9d3": "666b14b7d27fda7c2fe797fe040beb66b485c261b6af37f703b533e463df3cb9",
    # M87 stage 2: a variable in two checker's tests (code false positives, no PII).
    "0ccda400b2b60dd7f02c5996dccfd71560b07d74": "f6ea72f20709f5c940e9b92b172ca724d1de437059d38cd2d6fbc00b8198fbc1",
    "2ade551b400e22e04d269cf0130652ff731989a6": "1b0c7f2991403b76d9e5cf2f6aafe9cd702eb35a8b97dd27fe4c671e39ccadca",
    # M87 stage 3: test ids in two parameter lists (naming only, no PII).
    "334da3431c4f77cf0958b8b150ba67aba0a9ce30": "9fd9963c5a61c8b52a8324ebf94f1d0da177cea249d2df933f1db1141ee24a16",
}
# The stack's own commits, same rule: a constant in a test (M87 stage 2, no PII).
STACK_SCAN_EXCEPTIONS = {
    "25d8a52e97af7839336e6ca0734136aa93651993": "a59fba27ff3815ac14ce0501fd02473a9951c4f71f5a0a2b4c2fb2ca4bc44062",
}
AUDITS = ("check_upstream_parity.py", "check_upstream_symbols.py", "check_upstream_deletions.py", "check_fork_markers.py",
          "check_dead_helpers.py", "check_body_divergence.py", "check_upstream_registries.py", "check_call_arguments.py")
GITLINKS = {"src/mlx-vlm": "mlx-vlm", "src/mlx-serve": "mlx-serve"}
BFCL_TESTS = tuple(f"bench/tests/{name}.py" for name in (
    "test_bfcl", "test_bfcl_failure_robustness", "test_bfcl_handler", "test_run_bfcl_guard",
))
BFCL_JUNIT = ".gate-bfcl-junit.xml"
EVIDENCE_REF = "refs/heads/evidence"  # P447
SEMVER_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")  # P448: stack releases
FORK_EXTRAS = ("pytest-subtests", "pytest-asyncio", "cryptography>=43.0.0", "psutil")  # psutil: P452 topology tests
SIBLING = "mlx-serve"                 # M80: the mlx-vlm gate's sibling clone, `<run>/mlx-serve` beside `<run>/mlx-vlm`
SIBLING_MARKER = "requires_mlx_serve"  # M80: a test carrying it must pass in the mlx-vlm gate
PYTEST_NO_ADDOPTS = ("-o", "addopts=")  # M80: the mlx-vlm pytest runs ignore configured addopts ...
PYTEST_ENV_DROP = {"PYTEST_ADDOPTS": None, "PYTEST_PLUGINS": None}  # ... and these (None = removed from the environment)
PUSHED_REF = "refs/remotes/origin/main"       # S25-P10: GitHub's last-pushed `main`, as the source repository records it
PUSHED_BASE_ENV = "GATE_PUSHED_BASE"          # S25-P10: exported to the stack gate's pytest run
GATE_BASE_REF = "refs/gate/pushed-base"       # S25-P10: the pushed base fetched into the scratch clone


STACK_PARALLEL_LOCK = "benchmark/requirements-stack-gate.lock"
STACK_PARALLEL_LOCK_ENV = "MLX_STACK_GATE_PARALLEL_LOCK"
# C432: the stack suite runner's own files (stack-only policy inputs: never in a fork's digest), the explicit worker count,
# the run token every descendant inherits (the survivor sweep finds detached children by it), the Docker start rule and the
# quarantine list of the scheduled serial reference (C439; a file in the gate dir, outside the lane policy).
STACK_RUNNER_FILES = ("stack_suite.py", "stack_lanes.py", "stack_gate_lanes.json")
STACK_WORKERS_ENV = "MLX_STACK_GATE_WORKERS"
STACK_RUN_TOKEN_ENV = "MLX_STACK_GATE_RUN_TOKEN"
STACK_DOCKER_ENV = "MLX_STACK_GATE_DOCKER"
STACK_QUARANTINE_ENV = "MLX_STACK_GATE_QUARANTINE"
STACK_QUARANTINE = "stack-quarantine.json"
STACK_SUITE_DIR = ".gate-junit.stack-suite"
STACK_SUITE_RECEIPT = "suite-receipt.json"
STACK_SUITE_LANES = "lanes.json"


class GateError(RuntimeError):
    pass


# ------------------------------------------------------------------ pure helpers
def identity(url):
    m = re.search(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url or "")
    if not m:
        return None
    return next((repo for repo, path in CANONICAL.items() if path == m.group(1)), None)


def parity_ref(workflow_text):
    m = re.search(r"^\s*UPSTREAM_SYNC_REF:\s*([\w./-]+)\s*$", workflow_text, re.MULTILINE)
    if not m:
        raise GateError("upstream-parity.yml: no UPSTREAM_SYNC_REF")
    return m.group(1)


def sync_ref_text(text):
    """The first non-blank, non-comment line of a fork's `.upstream-sync-ref` (the file its `dev/ci.py` reads)."""
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return line
    raise GateError(".upstream-sync-ref: no ref")


def audit_argvs(py, ref, audits=None):
    """`audits`: the fork's own (script, extra args) list at the sha (`audits_at`); None = the S layout's eight."""
    if audits is None:
        audits = [(name, ("--strict",) if name == "check_upstream_deletions.py" else ()) for name in AUDITS]
    return [[py, f"dev/{name}", "--upstream-ref", ref, *extra] for name, extra in audits]


def policy_digest(repo, gate_source, baseline, parity, audits=None):
    doc = dict(repo=repo, canonical=CANONICAL[repo], gate=hashlib.sha256(gate_source).hexdigest(), baseline=baseline,
               parity=parity)
    if audits is not None:
        doc["audits"] = [[name, list(extra)] for name, extra in audits]
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()


def busy_problems(ps_text, listeners, my_pid):
    from bench.chain_ops import BUSY

    out = []
    for line in ps_text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2 or not parts[0].isdigit() or int(parts[0]) == my_pid:
            continue
        if "bench.p426_wave1" in parts[1] or any(b in parts[1] for b in BUSY):
            out.append(line.strip()[:200])
    if listeners:
        out.append(f"{listeners} listener(s) on :8000")
    return out


def imports_inside(output, scratch):
    files = output.split()
    return len(files) == 2 and all(str(Path(f).resolve()).startswith(str(Path(scratch).resolve()) + os.sep) for f in files)


def skipped_from_junit(path):
    if not Path(path).exists():
        return None
    root = ET.parse(path).getroot()
    return sorted(f"{tc.get('classname')}::{tc.get('name')}" for tc in root.iter("testcase") if tc.find("skipped") is not None)


def ran_and_passed_from_junit(path):
    if not Path(path).exists():
        return None
    root = ET.parse(path).getroot()
    clean = {}
    for tc in root.iter("testcase"):
        tid = f"{tc.get('classname')}::{tc.get('name')}"
        clean[tid] = clean.get(tid, True) and all(tc.find(k) is None for k in ("skipped", "failure", "error"))
    return sorted(tid for tid, ok in clean.items() if ok)


def marked_from_junit(path, marker=SIBLING_MARKER):
    """M80: junit ids of testcases carrying a `<property>` whose name or value is `marker`."""
    if not Path(path).exists():
        return []
    root = ET.parse(path).getroot()
    return sorted({f"{tc.get('classname')}::{tc.get('name')}" for tc in root.iter("testcase")
                   if any(marker in (p.get("name"), p.get("value")) for p in tc.iter("property"))})


def nodeid_to_junit(nodeid):
    """`a/b/test_x.py::C::test_y[p]` → `a.b.test_x.C::test_y[p]` (pytest's junit classname::name); None if not a test node id."""
    match = re.fullmatch(r"([^\s:][^:\r\n]*\.py)::(\w+(?:::\w+)*)(\[.*\])?", nodeid)
    if not match:
        return None
    path, names, params = match.groups()
    mod = path[:-3].replace("/", ".").replace("\\", ".")
    *classes, name = names.split("::")
    return f"{'.'.join([mod, *classes])}::{name}{params or ''}"


def marked_from_listing(output):
    """M80: junit ids from a `pytest --collect-only -q -m <marker>` listing (one node id per line; summary lines ignored).
    GateError when the listing cannot be read as node ids: per-file counts (`-qq`) or a collected count that differs."""
    listing = re.split(r"^=+ warnings summary =+$", output, maxsplit=1, flags=re.MULTILINE)[0]
    ids = sorted({j for j in (nodeid_to_junit(line) for line in listing.splitlines()) if j})
    if any(re.fullmatch(r"\S+\.py: \d+", line.strip()) for line in listing.splitlines()):
        raise GateError(f"{SIBLING_MARKER} listing holds per-file counts, not test ids (extra -q?)")
    m = re.search(r"^(\d+)(?:/\d+)? tests? collected", output, re.MULTILINE)
    if m and int(m.group(1)) != len(ids):
        raise GateError(f"{SIBLING_MARKER} listing: {m.group(1)} collected but {len(ids)} test ids read")
    return ids


# ------------------------------------------------------------------ steps
@dataclasses.dataclass
class Step:
    name: str
    argv: list
    cwd: Path
    env: dict = dataclasses.field(default_factory=dict)
    check: str = None  # "imports" | "artifacts"


def _workdir():
    wd = os.environ.get("STACK_WORKDIR")
    if not wd:
        raise GateError("STACK_WORKDIR is not set (source the machine config)")
    return wd


def sibling_path(scratch):
    """M80: the sibling mlx-serve clone of an mlx-vlm scratch (`<run>/mlx-vlm` → `<run>/mlx-serve`)."""
    return Path(scratch).parent / SIBLING


def steps_for(repo, scratch, parity, audits=None, pushed_base=None):
    """mlx-vlm (M80): `scratch` is the fork clone `<run>/mlx-vlm`; `sibling` / `sibling-sync` (in `<run>/mlx-serve`) always
    follow `clone`. stack (S25-P10): the pytest step exports `pushed_base` as `GATE_PUSHED_BASE` (None removes it)."""
    s = Path(scratch)
    junit = f"--junitxml={s / '.gate-junit.xml'}"
    if repo == "stack":
        py = str(s / ".venv-bench" / "bin" / "python")
        bfcl = str(s / ".venv-bfcl" / "bin" / "python")
        historical = str(s / ".venv-p371" / "bin" / "python")
        venv = ["uv", "venv", "--python", "3.12", "--python-preference", "only-managed"]
        pytest = ["-m", "pytest", "-q", "-p", "no:cacheprovider"]
        env = {"STACK_WORKDIR": _workdir_or_placeholder(), "NLTK_DATA": os.environ.get("NLTK_DATA", ""),
               PUSHED_BASE_ENV: pushed_base, **PYTEST_ENV_DROP}
        return [
            Step("clone", [], s),
            Step("submodules", [], s),
            Step("venv", [*venv, str(s / ".venv-bench")], s),
            Step("venv-sync", ["uv", "pip", "sync", "--python", py, "benchmark/requirements-bench.lock"], s),
            Step("venv-check", ["uv", "pip", "check", "--python", py], s),
            Step("serving-lock-alignment", [py, "scripts/check_benchmark_lock.py"], s),
            Step("imports", [py, "-c", "import mlx_vlm, mlx_serve; print(mlx_vlm.__file__, mlx_serve.__file__)"], s,
                 check="imports"),
            Step("p371-venv", ["uv", "venv", "--python", "3.12.15", "--python-preference", "only-managed",
                               str(s / ".venv-p371")], s),
            Step("p371-venv-sync", ["uv", "pip", "sync", "--python", historical, "benchmark/requirements-p371.lock"], s),
            Step("p371-venv-check", ["uv", "pip", "check", "--python", historical], s),
            Step("bfcl-venv", [*venv, str(s / ".venv-bfcl")], s),
            Step("bfcl-venv-sync", ["uv", "pip", "sync", "--python", bfcl, "benchmark/requirements-bfcl.lock"], s),
            Step("bfcl-venv-check", ["uv", "pip", "check", "--python", bfcl], s),
            Step("bfcl-pytest", [bfcl, *pytest, f"--junitxml={s / BFCL_JUNIT}", *BFCL_TESTS], s / "benchmark",
                 env={**env, "BFCL_PROJECT_ROOT": str(s / ".gate-bfcl-unit")}),
            Step("bfcl-smoke", [bfcl, "benchmark/bfcl_http_smoke.py"], s),
            # The general suite leaves the BFCL modules out by itself (`bench/tests/conftest.py`): the lane runner takes
            # exactly this argv.
            Step("pytest", [py, "-m", "bench.stack_suite", "-q", "-p", "no:cacheprovider", junit, "bench/tests/"], s / "benchmark",
                 env={**env, STACK_PARALLEL_LOCK_ENV: str((s / STACK_PARALLEL_LOCK).resolve()),
                      STACK_WORKERS_ENV: str(_stack_workers()), STACK_RUN_TOKEN_ENV: run_token(s),
                      STACK_DOCKER_ENV: "required"}),
        ]
    if repo == "mlx-vlm":
        py = str(s / ".venv" / "bin" / "python")
        sib = sibling_path(s)
        return [
            Step("clone", [], s),
            Step("sibling", [], sib),
            Step("sibling-sync", ["uv", "sync", "--frozen", "--all-extras"], sib),
            Step("upstream", ["git", "fetch", "--quiet", "--no-tags", "upstream", "main", "+refs/tags/*:refs/tags/*"], s),
            Step("sync", ["uv", "sync", "--python", "3.12", "--locked", "--extra", "test"], s),
            Step("extras", ["uv", "pip", "install", "--python", py, *FORK_EXTRAS], s),
            Step("pre-commit", ["uvx", "pre-commit", "run", "--all-files"], s),
            *[Step(f"audit:{i}", argv, s) for i, argv in enumerate(audit_argvs(py, parity, audits))],
            Step("pytest", [py, "-m", "pytest", "-q", *PYTEST_NO_ADDOPTS, junit, "mlx_vlm/tests"], s, env=dict(PYTEST_ENV_DROP)),
        ]
    if repo == "mlx-serve":
        return [
            Step("clone", [], s),
            Step("sync", ["uv", "sync", "--python", "3.12", "--locked", "--extra", "dev", "--extra", "all"], s),
            Step("ruff-check", ["uv", "run", "--no-sync", "ruff", "check", "src/"], s),
            Step("ruff-format", ["uv", "run", "--no-sync", "ruff", "format", "--check", "src/", "tests/"], s),
            Step("pytest", ["uv", "run", "--no-sync", "pytest", "-q", junit, "tests/"], s),
            Step("build", ["uv", "build", "--out-dir", str(s / ".gate-dist")], s, check="artifacts"),
        ]
    raise GateError(f"unknown repo {repo!r}")


def _hold_running(wd):
    """B2 spec 9: own `gate/RUNNING` under the arbiter, held while the gate works; `p426/SEQUENCER.lock` / `p426/LEG.lock` held
    (a Wave-2 sequencer or a P426 chain leg is running) is a refusal."""
    from bench import p426_locks

    try:
        return p426_locks.acquire("gate", wd)
    except p426_locks.LockRefused as exc:
        raise GateError(str(exc)) from None


def _workdir_or_placeholder():
    return os.environ.get("STACK_WORKDIR", "")  # validated by `run` / `main` (P445: the suite keeps it set)


def _stack_workers():
    """C432 Design 5: the configured worker count (never inherited from the caller's environment). This is the step's
    declared value; `run` replaces it after the clone is checked out by the TARGET's own count (`target_stack_workers`)."""
    from bench import stack_lanes
    return stack_lanes.configured_workers()


LEGACY_STACK_WORKERS = 1   # a pre-C432 runner (no `bench/stack_lanes.py`): its supported serial count (`MLX_STACK_GATE_WORKERS=1`)


def target_stack_workers(scratch):
    """Ledger r2 row 4: (count, source) for the stack pytest step, decided from the checked-out TARGET clone — its own C432
    lane policy's `workers` (`benchmark/bench/stack_gate_lanes.json`), or, for a pre-C432 target whose runner has no lane
    policy, that runner's supported serial count. A C432 target whose policy is missing or malformed refuses."""
    bench = Path(scratch) / "benchmark" / "bench"
    if not (bench / "stack_lanes.py").is_file():
        return LEGACY_STACK_WORKERS, "pre-C432 target runner: serial"
    policy = bench / "stack_gate_lanes.json"
    try:
        doc = json.loads(policy.read_text(encoding="utf-8"))
        workers, limit = doc["workers"], doc["max_workers"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise GateError(f"the target's lane policy {policy.name} is unreadable ({type(exc).__name__}): refused") from None
    if not (isinstance(workers, int) and isinstance(limit, int) and not isinstance(workers, bool) and 1 <= workers <= limit):
        raise GateError(f"the target's lane policy {policy.name} has no valid worker count: refused")
    return workers, f"the target's {policy.name}"


def run_token(scratch):
    """C432 Design 7: the token the stack pytest step's descendants inherit (unique per run: the scratch path is)."""
    return hashlib.sha256(str(Path(scratch)).encode()).hexdigest()[:32]


def _real_sweep(token):
    """C432 Design 7: kill and record every surviving process carrying the run token (detached children included)."""
    from bench import stack_suite
    return stack_suite.sweep(token, exclude={os.getpid()})


_STACK_PHASES = (["setup", "call", "teardown"], ["setup", "teardown"])


def derive_stack_verdict(lanes):
    """C432 ledger rows 1 + 2: the gate's own verdict from the lane manifest's per-node outcomes and lane exit codes, never
    the suite's verdict. (verdict, problems): INCOMPLETE when a selected node did not execute exactly once with a complete
    phase sequence, or a lane / worker exit status disagrees with its reports (nonzero with no failed report is a failure
    the serial run reports that no test carries; zero with a failed report is inconsistent); else FAIL on any failed
    report; else PASS."""
    problems = []
    if not isinstance(lanes, dict) or not isinstance(lanes.get("reports"), list) or not isinstance(lanes.get("selected"), list):
        return "INCOMPLETE", ["stack suite: the lane manifest has no per-node reports"]
    if not all(isinstance(n, str) for n in lanes["selected"]) or not all(
            isinstance(r, dict) and isinstance(r.get("nodeid"), str) and isinstance(r.get("lane"), (str, type(None)))
            and isinstance(r.get("worker"), (str, type(None))) for r in lanes["reports"]):
        return "INCOMPLETE", ["stack suite: the lane manifest holds damaged node or report entries"]
    exits = lanes.get("lane_exits") if isinstance(lanes.get("lane_exits"), dict) else {}
    by_node, by_lane, by_worker = {}, {}, {}
    for r in lanes["reports"]:
        by_node.setdefault(r.get("nodeid"), []).append(r)
        by_lane.setdefault(r.get("lane"), []).append(r)
        if r.get("lane") == "parallel":
            by_worker.setdefault(r.get("worker"), []).append(r)
    selected = lanes["selected"]
    selected_set = set(selected)       # built once (fix round 4: the per-node rebuild was quadratic)
    missing = [n for n in selected if n not in by_node]
    extra = [n for n in by_node if n not in selected_set]
    if missing or extra or len(selected_set) != len(selected):
        problems.append(f"stack suite: selected nodes not executed exactly once (missing {missing[:3]}, unexpected {extra[:3]})")
    for node, phases in by_node.items():
        shape = [r.get("phase") for r in phases]
        if shape not in _STACK_PHASES or (shape == _STACK_PHASES[1] and phases[0].get("outcome") == "passed"):
            problems.append(f"stack suite: incomplete or duplicate execution for {node} ({shape})")

    def check(label, status, reports):
        failed = any(r.get("outcome") == "failed" for r in reports)
        if status == 1 and not failed:
            problems.append(f"stack suite: {label} exited 1 with no failed report")
        elif status == 0 and failed:
            problems.append(f"stack suite: {label} exited 0 with a failed report")
        elif status == 5 and reports:
            problems.append(f"stack suite: {label} exited 5 (no tests) with reports")
        elif status not in (0, 1, 5):
            problems.append(f"stack suite: {label} exited {status!r}")

    for lane in sorted(set(by_lane) | set(exits), key=str):
        if lane not in ("parallel", "serial") or not isinstance(exits.get(lane), dict):
            problems.append(f"stack suite: {lane!r} lane has no exit status in the lane manifest")
            continue
        check(f"{lane} lane", exits[lane].get("rc"), by_lane.get(lane, []))
        if lane == "parallel":
            workers = exits[lane].get("workers")
            workers = workers if isinstance(workers, dict) else {}
            for worker in sorted(set(workers) | set(by_worker), key=str):
                if worker not in workers:
                    problems.append(f"stack suite: worker {worker} has no exit status in the lane manifest")
                    continue
                check(f"worker {worker}", workers[worker], by_worker.get(worker, []))
    if "serial" not in exits:
        problems.append("stack suite: the serial lane has no exit status in the lane manifest")
    docker = lanes.get("docker")
    if not isinstance(docker, dict) or not isinstance(docker.get("outages"), list):
        problems.append("stack suite: the lane manifest has no Docker record")
        docker = {}
    if problems:
        return "INCOMPLETE", problems
    if any(r.get("outcome") == "failed" for r in lanes["reports"]):
        return "FAIL", []
    if docker.get("required") and docker.get("outages"):
        # Ledger r2 row 10: a Docker-required run with a recorded outage window is never a PASS (no retry).
        return "INCOMPLETE", [f"stack suite: a Docker outage was recorded during a Docker-required run "
                              f"({len(docker['outages'])} window(s))"]
    return "PASS", []


def _evidence_problems(doc, lanes, expected_workers):
    """Ledger r2 row 6: the receipt's claims about what ran, checked against the lane manifest and the count the gate set —
    the observed workers (`xdist_workers`), the worker exit records (`lane_exits.parallel.workers`) and the budget agree (a
    widened run: N workers gw0..gw(N-1), each with an exit record; a serial run: no parallel lane, no workers); the
    classification hash is recomputed from the manifest's module rows; the module rows' lanes agree with the reports'; a
    push-gate run is never a validation run (no order seed, the count the gate set)."""
    from bench import stack_lanes

    problems = []
    lanes = lanes if isinstance(lanes, dict) else None
    if expected_workers is not None and doc.get("worker_budget") != expected_workers:
        problems.append(f"stack suite: worker budget {doc.get('worker_budget')!r} is not the {expected_workers} the gate set")
    if doc.get("order_seed") is not None or (lanes or {}).get("order_seed") is not None:
        problems.append("stack suite: an order-perturbed validation run is never a push-gate run")
    if lanes is None:
        return problems
    if lanes.get("mode") != doc.get("mode") or lanes.get("workers") != doc.get("worker_budget"):
        problems.append(f"stack suite: the lane manifest ({lanes.get('mode')!r}, {lanes.get('workers')!r} workers) disagrees "
                        f"with the receipt ({doc.get('mode')!r}, {doc.get('worker_budget')!r})")
    exits = lanes.get("lane_exits") if isinstance(lanes.get("lane_exits"), dict) else {}
    parallel = exits.get("parallel")
    observed = doc.get("xdist_workers")
    if doc.get("mode") == "parallel":
        budget = doc.get("worker_budget")
        records = sorted((parallel or {}).get("workers") or {}) if isinstance(parallel, dict) else []
        want = [f"gw{i}" for i in range(budget)] if isinstance(budget, int) and budget > 1 else None
        if want is None or records != sorted(want) or observed != budget:
            problems.append(f"stack suite: a widened run claims {observed!r} observed workers on a budget of {budget!r} over "
                            f"worker exit records {records[:4]}{'...' if len(records) > 4 else ''}")
    elif doc.get("mode") == "serial":
        if parallel is not None or observed:
            problems.append(f"stack suite: a serial-mode run with a parallel lane or {observed!r} workers")
    modules = lanes.get("modules")
    if not isinstance(modules, dict) or not all(isinstance(r, dict) for r in modules.values()):
        problems.append("stack suite: the lane manifest has no module rows")
        return problems
    if stack_lanes.classification_sha256(modules) != doc.get("classification_sha256"):
        problems.append("stack suite: the receipt's classification hash is not the lane manifest's module rows")
    lane_of = {}
    for key, row in modules.items():
        lane_of[key] = row.get("lane")
    for r in lanes.get("reports") or []:
        if not isinstance(r, dict):
            problems.append("stack suite: the lane manifest holds a damaged report entry")
            break
        node_file = str(r.get("nodeid", "")).partition("::")[0]
        key = next((k for k in (node_file, node_file.partition("/")[2]) if k in lane_of), None)
        if key is None or lane_of[key] != r.get("lane"):
            problems.append(f"stack suite: report {r.get('nodeid')!r} ran in lane {r.get('lane')!r}, its module row says "
                            f"{lane_of.get(key)!r}")
            break
    return problems


def _stack_suite_facts(scratch, rc, expected_workers=None):
    """C432 Design 8: (record, problems, evidence files) from the clone's suite receipt. The clone's runner is C432-aware when
    it ships `bench/stack_lanes.py`; then its receipt must exist and match the runner files, and the gate re-derives the
    verdict from the lane manifest (`derive_stack_verdict`): the suite's own verdict and the step's exit status must both
    agree with it, and the receipt's evidence claims must agree with the manifest (`_evidence_problems`).
    `expected_workers`: the count the gate set on the step."""
    bench = Path(scratch) / "benchmark" / "bench"
    if not (bench / "stack_lanes.py").is_file():
        return None, [], []
    files = {name: hashlib.sha256((bench / name).read_bytes()).hexdigest() for name in STACK_RUNNER_FILES
             if (bench / name).is_file()}
    executed = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    suite_dir = Path(scratch) / STACK_SUITE_DIR
    try:
        doc = json.loads((suite_dir / STACK_SUITE_RECEIPT).read_text())
    except (OSError, ValueError) as exc:
        return dict(runner_sha256=executed), [f"stack suite: no readable {STACK_SUITE_RECEIPT} ({type(exc).__name__})"], []
    record = {k: doc.get(k) for k in ("verdict", "mode", "mode_reason", "worker_budget", "workers_configured", "workers_source",
                                      "xdist_workers", "topology", "classification_sha256", "policy_sha256", "lanes", "wall_s",
                                      "warnings", "worker_setup", "docker", "swept", "memory", "stale_approvals",
                                      "shared_inputs", "quarantine", "quarantined", "unclassified", "failed_tests", "problems",
                                      "evidence", "split", "split_landed", "order_seed")}
    record["runner_sha256"] = executed
    problems = []
    if (doc.get("runner") or {}).get("sha256") != executed:
        problems.append("stack suite: the receipt's runner hash is not the clone's runner")
    keep = [suite_dir / STACK_SUITE_RECEIPT]
    lanes_path = suite_dir / STACK_SUITE_LANES
    lanes = None
    if lanes_path.is_file():
        keep.append(lanes_path)
        data = lanes_path.read_bytes()
        if hashlib.sha256(data).hexdigest() == (doc.get("evidence") or {}).get(STACK_SUITE_LANES):
            try:
                lanes = json.loads(data)
            except ValueError:
                lanes = None
    if lanes is None:
        derived, why = "INCOMPLETE", ["stack suite: no lane manifest to re-derive the verdict from (lanes.json missing, "
                                      "unreadable or not the recorded one)"]
    else:
        derived, why = derive_stack_verdict(lanes)
    record["derived_verdict"] = derived
    if doc.get("verdict") in ("PASS", "FAIL") or rc == 0:
        # A refused or self-declared incomplete run that exits nonzero fails the gate as it stands; anything that claims an
        # outcome is checked against the gate's own reading of the per-node outcomes and lane exits.
        problems += why
        problems += _evidence_problems(doc, lanes, expected_workers)
        if derived != doc.get("verdict"):
            problems.append(f"stack suite: re-derived verdict {derived} disagrees with the suite's {doc.get('verdict')!r}")
    if (rc == 0) != (doc.get("verdict") == "PASS"):
        problems.append(f"stack suite: verdict {doc.get('verdict')!r} disagrees with exit status {rc}")
    if (rc == 0) != (derived == "PASS"):
        problems.append(f"stack suite: re-derived verdict {derived} disagrees with exit status {rc}")
    if doc.get("verdict") == "PASS" and doc.get("mode") == "parallel":
        for key in ("classification_sha256", "xdist_workers", "worker_setup", "lanes"):
            if not doc.get(key):
                problems.append(f"stack suite: a widened PASS without {key}")
    return record, problems, keep


# ------------------------------------------------------------------ effects
def _git(cwd, *a, check=True):
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise GateError(f"git {' '.join(a)} in {cwd}: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def pushed_base(live):
    """S25-P10: the source repository's `refs/remotes/origin/main` (GitHub's last-pushed `main`); GateError when absent."""
    sha = _git(live, "rev-parse", "--verify", "--quiet", f"{PUSHED_REF}^{{commit}}", check=False)
    if not sha:
        raise GateError(f"no pushed base: {live} has no {PUSHED_REF} (fetch origin first)")
    return sha


def resolve_pushed_base(repo, environ=None):
    """S25-P10: the base of a "this build" diff — `GATE_PUSHED_BASE` (a full sha, exported by the stack gate), else
    `refs/remotes/origin/main` of a checkout whose `origin` is the canonical GitHub stack remote. Never the local `main`, which
    can contain the build. GateError when neither holds or the commit is not in `repo`."""
    environ = os.environ if environ is None else environ
    sha = environ.get(PUSHED_BASE_ENV)
    if sha:
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise GateError(f"{PUSHED_BASE_ENV}={sha!r} is not a full commit sha")
        source = PUSHED_BASE_ENV
    else:
        if identity(_git(repo, "remote", "get-url", "origin", check=False)) != "stack":
            raise GateError(f"no pushed base: {PUSHED_BASE_ENV} is unset and the origin of {repo} is not the canonical stack "
                            f"remote (a gate clone's origin is the local repository; the stack gate exports {PUSHED_BASE_ENV})")
        sha, source = pushed_base(repo), PUSHED_REF
    if _git(repo, "cat-file", "-t", sha, check=False) != "commit":
        raise GateError(f"pushed base {sha} ({source}) is not a commit in {repo}")
    return sha


def _fetch_pushed_base(scratch, live, base):
    """S25-P10: the scratch clone holds the pushed base even when only `refs/remotes/origin/main` reaches it."""
    _git(scratch, "fetch", "--quiet", "--no-tags", str(live), f"+{PUSHED_REF}:{GATE_BASE_REF}")
    if _git(scratch, "rev-parse", f"{GATE_BASE_REF}^{{commit}}") != base:
        raise GateError(f"{PUSHED_REF} of {live} moved during the run (want {base})")


def clone_scratch(live, sha, dest):
    dest = Path(dest)
    if dest.exists():
        raise GateError(f"{dest} exists")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", "--no-checkout", str(live), str(dest)], check=True,
                   capture_output=True)
    _git(dest, "-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", sha)
    if _git(dest, "rev-parse", "HEAD") != sha:
        raise GateError(f"scratch HEAD != {sha}")
    return dest


def _submodules(scratch, live):
    """The exact gitlinks, cloned from the local sibling forks (refuse when a gitlink is absent locally)."""
    for path, repo in GITLINKS.items():
        sha = _git(scratch, "ls-tree", "HEAD", path).split()[2]
        sibling = Path(live).parent / repo
        if _git(sibling, "cat-file", "-t", sha, check=False) != "commit":
            raise GateError(f"{path} gitlink {sha} is not in {sibling}")
        target = Path(scratch) / path
        if target.exists():
            shutil.rmtree(target)
        clone_scratch(sibling, sha, target)


def pinned_mlx_serve(live, override=None, stack=None):
    """M80: the mlx-serve sha an mlx-vlm run pairs with — `override` (`--mlx-serve-sha`) if given, else the `src/mlx-serve`
    gitlink of the stack repository's HEAD (`stack`, default `_stack_repo()`); GateError unless it is a commit in
    `<live>.parent / "mlx-serve"`. Returns the full sha."""
    source = Path(live).parent / SIBLING
    if not (source / ".git").exists():
        raise GateError(f"no mlx-serve checkout at {source}: an mlx-vlm run always pairs with ../mlx-serve")
    if override:
        if not re.fullmatch(r"[0-9a-fA-F]{4,40}", override):
            raise GateError(f"--mlx-serve-sha {override!r} is not a hex commit sha")
        sha = override
    else:
        stack = Path(stack) if stack is not None else _stack_repo()
        row = _git(stack, "ls-tree", "HEAD", "src/mlx-serve", check=False).split()
        if len(row) < 3 or row[1] != "commit":
            raise GateError(f"no src/mlx-serve gitlink at the HEAD of {stack} (pass --mlx-serve-sha)")
        sha = row[2]
    if _git(source, "cat-file", "-t", sha, check=False) != "commit":
        raise GateError(f"mlx-serve {sha} is not a commit in {source}")
    return _git(source, "rev-parse", f"{sha}^{{commit}}")


def _real_runner(argv, cwd, env):
    merged = {k: v for k, v in {**os.environ, **env}.items() if v is not None}   # a None value removes the variable (M80)
    r = subprocess.run(argv, cwd=cwd, env=merged, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr   # full: a FAIL keeps it beside the receipt (M75)


def _real_dirty(scratch, after_step):
    return _git(scratch, "status", "--porcelain", "--untracked-files=no", check=False) != ""


def _real_busy():
    ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    listeners = subprocess.run(["lsof", "-nP", "-t", "-iTCP:8000", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
    return busy_problems(ps, len(listeners.split()), my_pid=os.getpid())


def _artifacts(dist):
    d = Path(dist)
    return d.is_dir() and any(d.glob("*.whl")) and any(d.glob("*.tar.gz"))


def _gate_source(repo):
    source = Path(__file__)
    gate = source.read_bytes()
    if repo == "stack":
        for name in STACK_RUNNER_FILES:   # C432: the runner and its lane policy: stack-only policy inputs
            gate += b"\0" + source.with_name(name).read_bytes()
        gate += b"\0" + (source.parent.parent.parent / STACK_PARALLEL_LOCK).read_bytes()
    return gate


def _receipt_path(gate_dir, repo, sha, digest):
    gate_dir.mkdir(parents=True, exist_ok=True)
    base = gate_dir / f"{repo}-{sha}-{digest[:12]}"
    path, n = Path(f"{base}.json"), 1
    while True:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
            return path, fd
        except FileExistsError:
            path, n = Path(f"{base}-{n}.json"), n + 1


def current_parity(repo, live, sha):
    """The fork's upstream ref at the sha: `.upstream-sync-ref` when it has one (S′ layout), else the parity workflow (S)."""
    if repo != "mlx-vlm":
        return None
    if _git(live, "cat-file", "-t", f"{sha}:.upstream-sync-ref", check=False) == "blob":
        return sync_ref_text(_git(live, "show", f"{sha}:.upstream-sync-ref"))
    return parity_ref(_git(live, "show", f"{sha}:.github/workflows/upstream-parity.yml"))


def audits_at(live, sha):
    """The fork's gating audits at the sha: the `AUDITS` list of its own `dev/ci.py` (parsed, never executed); a sha without
    one (the S layout) has the fixed eight."""
    if _git(live, "cat-file", "-t", f"{sha}:dev/ci.py", check=False) != "blob":
        return [(name, ("--strict",) if name == "check_upstream_deletions.py" else ()) for name in AUDITS]
    for node in ast.parse(_git(live, "show", f"{sha}:dev/ci.py")).body:
        target = node.target if isinstance(node, ast.AnnAssign) else (node.targets[0] if isinstance(node, ast.Assign) else None)
        if isinstance(target, ast.Name) and target.id == "AUDITS":
            try:
                audits = [(name, tuple(extra)) for name, extra in ast.literal_eval(node.value)]
            except (ValueError, TypeError) as exc:
                raise GateError(f"dev/ci.py at {sha[:8]}: AUDITS is not a literal list of (script, args): {exc}") from exc
            if not audits or not all(isinstance(n, str) and all(isinstance(a, str) for a in e) for n, e in audits):
                raise GateError(f"dev/ci.py at {sha[:8]}: AUDITS is empty or malformed")
            return audits
    raise GateError(f"dev/ci.py at {sha[:8]}: no AUDITS list")


def _audits_for(repo, live, sha):
    return audits_at(live, sha) if repo == "mlx-vlm" else None


def digest_for(repo, sha, live, baselines):
    base = (Path(baselines) / f"{repo}.skips.txt")
    return policy_digest(repo, _gate_source(repo), base.read_text() if base.exists() else "<none>", current_parity(repo, live, sha),
                         _audits_for(repo, live, sha))


def _prefix_paths(entry):
    """Every dotted prefix of the entry's module part as a relative `.py` path, longest first; [] if underivable."""
    if "::" not in entry:
        return []
    parts = entry.split("::", 1)[0].split(".")
    if not all(p and p not in ("..", ".") and "/" not in p and "\\" not in p for p in parts):
        return []
    return [Path(*parts[:i - 1], parts[i - 1] + ".py") for i in range(len(parts), 0, -1)]


def _absent_allowed(entry, *, scratch, live, sha, junit_ids):
    """P627 v1.3: the baseline entry's test file was added on the live side after the histories diverged."""
    if entry in junit_ids:
        return False
    paths = _prefix_paths(entry)
    if not paths or any((Path(scratch) / p).is_file() for p in paths):
        return False  # v1.1 gated tree first
    tracked = [(p, _git(live, "ls-tree", "HEAD", "--", p.as_posix(), check=False)) for p in paths]
    tracked = [(p, row) for p, row in tracked if row]
    if len(tracked) != 1:
        return False
    rel, row = tracked[0]
    if row.split()[0] not in ("100644", "100755"):
        return False
    added = _git(live, "log", "--diff-filter=A", "--format=%H", "-1", "HEAD", "--", rel.as_posix(), check=False)
    if not added:
        return False
    base = _git(live, "merge-base", sha, "HEAD", check=False)
    if not base:
        return False
    return _is_ancestor(live, base, added) and not _is_ancestor(live, added, sha)


def _is_ancestor(live, a, b):
    r = subprocess.run(["git", "-C", str(live), "merge-base", "--is-ancestor", a, b], capture_output=True, text=True)
    return r.returncode == 0


def _junit_ids(path):
    return {f"{tc.get('classname')}::{tc.get('name')}" for tc in ET.parse(path).getroot().iter("testcase")}


def _bfcl_junit_problems(path):
    try:
        passed = ran_and_passed_from_junit(path)
        skipped = skipped_from_junit(path)
    except ET.ParseError as exc:
        return [f"BFCL pytest junit unreadable: {exc}"], 0
    if passed is None or skipped is None:
        return ["BFCL pytest junit not written"], 0
    modules = {p[:-3].replace("/", ".") for p in BFCL_TESTS}
    observed = {name.split("::", 1)[0].removeprefix("benchmark.") for name in passed}
    missing = sorted(module for module in modules if not any(
        candidate == module or candidate.startswith(module + ".") for candidate in observed))
    problems = [f"BFCL pytest had no passing tests in: {missing}"] if missing else []
    if skipped:
        problems.append(f"BFCL pytest skipped tests: {skipped}")
    return problems, len(passed)


def uses_marker(scratch, marker=SIBLING_MARKER):
    """M80: the fork's test sources (`mlx_vlm/tests/**/*.py`) mention the marker."""
    tests = Path(scratch) / "mlx_vlm" / "tests"
    return tests.is_dir() and any(marker in p.read_text(errors="replace") for p in tests.rglob("*.py") if p.is_file())


def _marked_problems(runner, scratch, passed_ids, junit):
    """M80: (problems, marked ids, listing output) — every `requires_mlx_serve` test (junit properties ∪ a `--collect-only` listing in the
    same scratch) must be among the passed ids; when the test sources use the marker the listing must name at least one."""
    py = str(Path(scratch) / ".venv" / "bin" / "python")
    argv = [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", *PYTEST_NO_ADDOPTS, "--collect-only", "-m", SIBLING_MARKER,
            "mlx_vlm/tests"]
    rc, out = runner(argv, scratch, dict(PYTEST_ENV_DROP))
    if rc not in (0, 5):  # 5: nothing selected
        return [f"{SIBLING_MARKER} listing: rc {rc}"], [], out
    try:
        listed = marked_from_listing(out)
    except GateError as exc:
        return [str(exc)], [], out
    if not listed and uses_marker(scratch):
        return [f"{SIBLING_MARKER} marked tests expected but none collected"], [], out
    marked = sorted(set(listed) | set(marked_from_junit(junit)))
    not_passed = [t for t in marked if t not in set(passed_ids)]
    return ([f"{SIBLING_MARKER} tests skipped: {not_passed}"] if not_passed else []), marked, out


def run(repo, sha, *, live, gate_dir, baselines, runner=_real_runner, busy=_real_busy, dirty=_real_dirty, artifacts=_artifacts,
        mlx_serve_sha=None, sweep=_real_sweep, stack_workers=None, quarantine=None):
    """`stack_workers`: the scheduled serial reference only (S37-P49: 1); a push-gate run decides the count from the target
    clone after checkout (`target_stack_workers`). `quarantine`: the C439 quarantine list the stack suite reads (default
    `<gate_dir>/stack-quarantine.json`)."""
    live, gate_dir = Path(live), Path(gate_dir)
    if busy():
        raise GateError("box busy: " + "; ".join(busy())[:400])
    if identity(_git(live, "remote", "get-url", "origin")) != repo:
        raise GateError(f"{live} origin is not the canonical {repo}")
    if mlx_serve_sha and repo != "mlx-vlm":
        raise GateError("--mlx-serve-sha pairs an mlx-vlm run only")
    sha = _git(live, "rev-parse", f"{sha}^{{commit}}")
    base = pushed_base(live) if repo == "stack" else None   # S25-P10: refused before any step when absent
    # M80: an mlx-vlm run always pairs — the pin resolves to a commit in `../mlx-serve` or the run is refused before any step
    paired = pinned_mlx_serve(live, mlx_serve_sha) if repo == "mlx-vlm" else None
    parity = current_parity(repo, live, sha)
    audits = _audits_for(repo, live, sha)
    baseline_file = Path(baselines) / f"{repo}.skips.txt"
    baseline = baseline_file.read_text() if baseline_file.exists() else None
    digest = policy_digest(repo, _gate_source(repo), baseline if baseline is not None else "<none>", parity, audits)
    run_dir = gate_dir / "scratch" / f"{repo}-{sha[:12]}-{time.time_ns()}"
    scratch = run_dir / "mlx-vlm" if repo == "mlx-vlm" else run_dir   # M80: the fork clone beside `<run>/mlx-serve`
    receipt = dict(repo=repo, sha=sha, policy_digest=digest, parity_ref=parity, python="3.12", steps=[], problems=[],
                   baseline_skips_ran=[], baseline_skips_absent=[], live_head=_git(live, "rev-parse", "HEAD", check=False),
                   started=time.strftime("%Y-%m-%d %H:%M:%S"),
                   not_covered="python 3.10 (fork CI)" if repo == "mlx-vlm" else
                   ("python 3.11 / 3.13 (CI matrix)" if repo == "mlx-serve" else None))
    if repo == "mlx-vlm":
        receipt["paired"] = {SIBLING: paired}
    if repo == "stack":
        receipt["pushed_base"] = base
    last = None          # (step name, full output) of the last step that ran — kept on FAIL (M75)
    junit_bytes = None
    bfcl_junit_bytes = None
    suite_diagnostics = []
    suite_evidence = []  # C432 Design 8: the suite receipt and lane manifest, kept for a PASS too
    pytest_rc = None
    workers_set = None
    try:
        for step in steps_for(repo, scratch, parity, audits, pushed_base=base):
            if busy():
                receipt["problems"].append(f"box became busy before {step.name}")
                break
            if repo == "stack" and step.name == "pytest":
                # Ledger r2 row 4: the count goes to the runner that will run it — the target clone's own policy (or a
                # pre-C432 runner's serial count), never the live gate's.
                count, source = ((stack_workers, "serial reference") if stack_workers is not None
                                 else target_stack_workers(scratch))
                workers_set = count
                receipt["stack_workers"] = dict(count=count, source=source)
                listed = Path(quarantine) if quarantine is not None else gate_dir / STACK_QUARANTINE
                step = dataclasses.replace(step, env={**step.env, STACK_WORKERS_ENV: str(count),
                                                      STACK_QUARANTINE_ENV: str(listed.resolve())})
            t0 = time.monotonic()
            if step.name == "clone":
                clone_scratch(live, sha, scratch)
                if base:
                    _fetch_pushed_base(scratch, live, base)
                rc, out = 0, ""
            elif step.name == "submodules":
                _submodules(scratch, live)
                rc, out = 0, ""
            elif step.name == "sibling":   # M80: `<live>.parent / "mlx-serve"` at the pinned sha, beside the fork clone
                clone_scratch(live.parent / SIBLING, paired, step.cwd)
                rc, out = 0, ""
            elif step.name == "upstream":
                _git(scratch, "remote", "add", "upstream", UPSTREAM_VLM)
                _git(scratch, "remote", "set-url", "--push", "upstream", "no_push")
                rc, out = runner(step.argv, step.cwd, step.env)
            else:
                rc, out = runner(step.argv, step.cwd, step.env)
            if step.name == "pytest":
                pytest_rc = rc
            last = (step.name, out)
            receipt["steps"].append(dict(name=step.name, argv=step.argv, rc=rc, seconds=round(time.monotonic() - t0, 1),
                                         summary=out[-600:]))
            if rc != 0:
                receipt["problems"].append(f"{step.name}: rc {rc}")
                break
            if step.check == "imports" and not imports_inside(out, scratch):
                receipt["problems"].append(f"imports resolve outside the scratch: {out.strip()[:300]}")
                break
            if step.check == "artifacts" and not artifacts(scratch / ".gate-dist"):
                receipt["problems"].append("build: wheel / sdist missing")
                break
            if step.name not in ("clone", "submodules", "sibling") and dirty(scratch, step.name):
                receipt["problems"].append(f"{step.name} left tracked files modified")
                break
        else:
            if repo == "stack":
                problems, n_passed = _bfcl_junit_problems(scratch / BFCL_JUNIT)
                receipt["bfcl_tests_passed"] = n_passed
                receipt["problems"] += problems
            junit = scratch / ".gate-junit.xml"
            skipped = skipped_from_junit(junit)
            passed_ids = ran_and_passed_from_junit(junit)
            receipt["skipped_tests"] = skipped or []
            if baseline is None:
                receipt["problems"].append(f"no skip baseline {baseline_file} — review the skipped tests, then commit it")
            if skipped is None or passed_ids is None:
                receipt["problems"].append("pytest junit not written")
            elif baseline is not None:
                want = sorted(l for l in baseline.splitlines() if l.strip())
                passed = set(passed_ids)
                missing = sorted(set(want) - set(skipped))
                receipt["baseline_skips_ran"] = [w for w in missing if w in passed]
                extra = sorted((collections.Counter(skipped) - collections.Counter(want)).elements())
                if extra:
                    receipt["problems"].append(f"skip list != baseline: +{extra} -{missing}")
                duplicated = sorted(w for w, n in collections.Counter(want).items() if n > 1)
                if duplicated:
                    receipt["problems"].append(f"skip baseline lists an entry more than once: {duplicated}")
                unexplained = [w for w in missing if w not in passed]
                ids = _junit_ids(junit) if unexplained else set()
                absent = [w for w in unexplained if _absent_allowed(w, scratch=scratch, live=live, sha=sha, junit_ids=ids)]
                receipt["baseline_skips_absent"] = sorted(absent)
                unexplained = [w for w in unexplained if w not in absent]
                if unexplained:
                    receipt["problems"].append(f"baseline skip neither skipped nor passed: {unexplained}")
            if repo == "mlx-vlm" and passed_ids is not None:   # M80: no marked test skips (or is deselected) silently
                problems, marked, out = _marked_problems(runner, scratch, passed_ids, junit)
                receipt[f"{SIBLING_MARKER}_tests"] = len(marked)
                if problems:
                    receipt["problems"] += problems
                    last = (SIBLING_MARKER, out)
    except (GateError, subprocess.CalledProcessError, OSError) as exc:
        receipt["problems"].append(f"{type(exc).__name__}: {exc}"[:600])
    finally:
        if repo == "stack":
            # C432 Design 7: before the lock is released (by `main`, after `run`) every survivor is swept and recorded.
            try:
                receipt["swept"] = sweep(run_token(scratch))
            except Exception as exc:  # noqa: BLE001 -- a failed sweep is recorded and fails the run, never skipped silently
                receipt["swept"] = None
                receipt["problems"].append(f"survivor sweep failed: {type(exc).__name__}: {exc}"[:300])
            if receipt["swept"]:   # recorded, never a verdict change (the serial reference has no such rule)
                receipt.setdefault("warnings", []).append(
                    f"{len(receipt['swept'])} process(es) survived the stack pytest step and were swept")
            if pytest_rc is not None:
                try:
                    facts, problems, suite_evidence = _stack_suite_facts(scratch, pytest_rc, expected_workers=workers_set)
                except Exception as exc:  # noqa: BLE001 -- damaged suite evidence fails the run with a receipt, never a crash
                    facts, problems, suite_evidence = None, [f"stack suite facts unreadable: {type(exc).__name__}: {exc}"[:300]], []
                if facts is not None:
                    receipt["stack_suite"] = facts
                receipt["problems"] += problems
        try:
            junit_bytes = (scratch / ".gate-junit.xml").read_bytes()
        except OSError:
            junit_bytes = None
        try:
            bfcl_junit_bytes = (scratch / BFCL_JUNIT).read_bytes() if repo == "stack" else None
        except OSError:
            bfcl_junit_bytes = None
        kept = []
        for path in suite_evidence:
            try:
                kept.append((f".stack-suite.{path.name}", path.read_bytes()))
            except OSError:
                receipt["problems"].append(f"stack suite evidence {path.name} unreadable")
        suite_evidence = kept
        if repo == "stack" and receipt["problems"]:
            for diagnostic in sorted((scratch / STACK_SUITE_DIR).glob("*")):
                if diagnostic.name not in ("parallel-install.log", "docker-modules.json") and not re.fullmatch(
                        r"(?:canonical|parallel(?:\.gw\d+)?|serial|merged)\.(?:json|xml)", diagnostic.name):
                    continue   # every worker id and every lane (C432 Design 6)
                if diagnostic.is_file() and not diagnostic.is_symlink():
                    try:
                        suite_diagnostics.append((f".stack-suite.{diagnostic.name}", diagnostic.read_bytes()))
                    except OSError:
                        pass  # Keep whatever the failed phase produced before scratch cleanup.
        shutil.rmtree(run_dir, ignore_errors=True)
    receipt["verdict"] = "PASS" if not receipt["problems"] and len(receipt["steps"]) == len(steps_for(repo, scratch, parity, audits)) \
        else "FAIL"
    receipt["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
    path, fd = _receipt_path(gate_dir, repo, sha, digest)
    receipt["failure_artifacts"] = []
    if receipt["verdict"] == "FAIL":
        keep = [(f".{last[0]}.log", last[1].encode())] if last and last[1] else []
        keep += [(".junit.xml", junit_bytes)] if junit_bytes is not None else []
        keep += [(".bfcl.junit.xml", bfcl_junit_bytes)] if bfcl_junit_bytes is not None else []
        keep += suite_diagnostics
        for suffix, data in keep:
            side = path.with_name(path.stem + suffix)
            try:
                sfd = os.open(side, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
                os.write(sfd, data)
                os.close(sfd)
                receipt["failure_artifacts"].append(side.name)
            except OSError as exc:
                receipt["problems"].append(f"failure artifact {side.name} not kept: {exc}"[:300])
    if repo == "stack":
        # C432 Design 8: a PASS keeps its evidence too (the suite receipt and the per-module lane manifest), receipt-linked.
        receipt["evidence_artifacts"] = []
        for suffix, data in suite_evidence:
            side = path.with_name(path.stem + suffix)
            try:
                sfd = os.open(side, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
                os.write(sfd, data)
                os.close(sfd)
                receipt["evidence_artifacts"].append(dict(name=side.name, sha256=hashlib.sha256(data).hexdigest()))
            except OSError as exc:
                receipt["problems"].append(f"evidence artifact {side.name} not kept: {exc}"[:300])
                receipt["verdict"] = "FAIL"
    os.write(fd, (json.dumps(receipt, indent=1) + "\n").encode())
    os.close(fd)
    return path


# ------------------------------------------------------------------ check (pre-push)
def pass_receipt(gate_dir, repo, sha, digest):
    """The file name of a PASS receipt for exactly `sha` under `digest`, else None."""
    for p in sorted(Path(gate_dir).glob(f"{repo}-{sha}-{digest[:12]}*.json")):
        try:
            doc = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if doc.get("verdict") == "PASS" and doc.get("sha") == sha and doc.get("policy_digest") == digest:
            return p.name
    return None


def has_pass(gate_dir, repo, sha, digest):
    return pass_receipt(gate_dir, repo, sha, digest) is not None


# ------------------------------------------------------------------ scheduled serial reference (S37-P49 / C439)
REFERENCE_DIR = "reference"            # the reference's own serial gate runs (receipts + evidence), never push receipts
REFERENCE_PREFIX = "reference-stack-"  # the reference records, beside the widened PASS receipts (never matching their glob)


def _read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def widened_pass(gate_dir, sha, digest):
    """(path, receipt) of a complete widened (parallel-mode) stack PASS receipt for exactly `sha` under `digest` — the gate's
    own re-derived verdict PASS too — else (None, None)."""
    for p in sorted(Path(gate_dir).glob(f"stack-{sha}-{digest[:12]}*.json")):
        doc = _read_json(p)
        suite = (doc.get("stack_suite") or {}) if isinstance(doc, dict) else {}
        if (isinstance(doc, dict) and doc.get("verdict") == "PASS" and doc.get("sha") == sha
                and doc.get("policy_digest") == digest and suite.get("mode") == "parallel"
                and suite.get("derived_verdict") == "PASS"):
            return p, doc
    return None, None


def reference_records(gate_dir):
    """[(path, record)] of every serial-reference record in `gate_dir`: reference receipts (`match: true`) and findings
    (`match: false`)."""
    out = []
    for p in sorted(Path(gate_dir).glob(f"{REFERENCE_PREFIX}*.json")):
        doc = _read_json(p)
        if isinstance(doc, dict) and doc.get("kind") == "serial-reference":
            out.append((p, doc))
    return out


def _kept_lanes(receipt_path, receipt):
    """The lane manifest kept beside a gate receipt, verified against the sha256 the receipt recorded for it."""
    name = f"{Path(receipt_path).stem}.stack-suite.{STACK_SUITE_LANES}"
    recorded = [a.get("sha256") for a in receipt.get("evidence_artifacts") or [] if a.get("name") == name]
    try:
        data = (Path(receipt_path).parent / name).read_bytes()
    except OSError as exc:
        raise GateError(f"{name}: not kept beside its receipt ({type(exc).__name__})") from None
    if not recorded or hashlib.sha256(data).hexdigest() != recorded[0]:
        raise GateError(f"{name}: not the lane manifest its receipt recorded")
    try:
        doc = json.loads(data)
    except ValueError:
        raise GateError(f"{name}: unreadable") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("reports"), list):
        raise GateError(f"{name}: no per-node reports")
    return doc


def compare_reference(widened_lanes, serial_lanes):
    """(diffs, differing node files): the selected set, node by node — setup / call / teardown outcome, xfail / XPASS kind
    (strict and lax distinct), normalised skip reason, collection skips — and the verdict (`stack_lanes.compare`)."""
    from bench import stack_lanes

    return stack_lanes.compare(widened_lanes, serial_lanes), stack_lanes.differing_node_files(widened_lanes, serial_lanes)


def _write_exclusive(base, doc):
    path, n = Path(f"{base}.json"), 1
    while True:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
            break
        except FileExistsError:
            path, n = Path(f"{base}-{n}.json"), n + 1
    os.write(fd, (json.dumps(doc, indent=1) + "\n").encode())
    os.close(fd)
    return path


def _complete_serial(serial_path, serial):
    """The kept lane manifest of a COMPLETE serial gate run (serial mode, the gate's re-derived verdict PASS or FAIL and the
    suite's own verdict the same, the lane manifest serial too), else GateError."""
    suite = serial.get("stack_suite") or {}
    if suite.get("mode") != "serial":
        raise GateError(f"the reference run was not a serial run (mode {suite.get('mode')!r})")
    if suite.get("derived_verdict") not in ("PASS", "FAIL") or suite.get("verdict") != suite.get("derived_verdict"):
        raise GateError(f"the reference run is not complete (suite {suite.get('verdict')!r}, re-derived "
                        f"{suite.get('derived_verdict')!r})")
    lanes = _kept_lanes(serial_path, serial)
    if lanes.get("mode") != "serial":
        raise GateError(f"the reference run's lane manifest is not serial (mode {lanes.get('mode')!r})")
    return lanes


def reference(sha, *, live, gate_dir, baselines, digest, run_fn=None):
    """S37-P49 / C439: the scheduled serial reference of a commit holding a complete widened PASS receipt. Runs the stack gate
    SERIALLY on that commit (`run(..., stack_workers=1)`, its receipt and evidence under `<gate>/reference/`) and compares its
    lane manifest with the widened one node by node (`compare_reference`). Returns (path, record):

      * a match writes a reference receipt `<gate>/reference-stack-<sha>-<policy12>[-n].json` (`match: true`) — what
        `release` requires for its exact commit (`require_reference`);
      * a mismatch writes a finding (same name, `match: false`, `finding: {id, modules}`) and adds the differing modules to
        the quarantine list `<gate>/stack-quarantine.json` (outside the lane policy; the planner runs them serial). The lane
        policy is never edited;
      * a serial run that is not complete (or a widened manifest that is not the recorded one) writes nothing and raises
        GateError: nothing was compared.

    Never a retry: a widened receipt that already has a reference receipt or a finding refuses."""
    from bench import stack_lanes

    run_fn = run_fn or run
    gate_dir = Path(gate_dir)
    widened_path, widened = widened_pass(gate_dir, sha, digest)
    if widened is None:
        raise GateError(f"stack {sha[:8]}: no complete widened PASS receipt under the current gate policy (nothing to "
                        f"reference)")
    done = [p.name for p, d in reference_records(gate_dir) if d.get("widened") == widened_path.name]
    if done:
        raise GateError(f"stack {sha[:8]}: {widened_path.name} already has a serial reference ({done[0]}): never a retry")
    a = _kept_lanes(widened_path, widened)
    quarantine = gate_dir / STACK_QUARANTINE
    serial_path = Path(run_fn("stack", sha, live=live, gate_dir=gate_dir / REFERENCE_DIR, baselines=baselines, stack_workers=1,
                              quarantine=quarantine))
    serial = _read_json(serial_path) or {}
    b = _complete_serial(serial_path, serial)
    diffs, node_files = compare_reference(a, b)
    record = dict(kind="serial-reference", sha=sha, policy_digest=digest, widened=widened_path.name,
                  serial=f"{REFERENCE_DIR}/{serial_path.name}", serial_verdict=serial.get("verdict"),
                  compared=time.strftime("%Y-%m-%d %H:%M:%S"), match=not diffs, differences=len(diffs), diffs=diffs[:200])
    if diffs:
        modules = sorted(set(a.get("modules") or {}) | set(b.get("modules") or {}))
        differing = stack_lanes.finding_modules(node_files, modules)
        finding = dict(id=f"ref-{sha[:12]}-{time.strftime('%Y%m%dT%H%M%S')}", sha=sha, at=record["compared"],
                       widened=widened_path.name, serial=record["serial"], modules=differing)
        added = stack_lanes.add_quarantine(quarantine, differing, finding)
        record["finding"] = dict(finding, quarantined=added, quarantine=quarantine.name,
                                 note="the differing modules run serial until re-audited; a module leaves the quarantine "
                                      "only by a reviewed edit of the quarantine list")
    return _write_exclusive(gate_dir / f"{REFERENCE_PREFIX}{sha}-{digest[:12]}", record), record


def require_reference(gate_dir, sha, digest):
    """`release` (C439): the stack PASS of its exact commit needs a reference receipt (a matching serial reference). No
    exception for a serial-mode PASS and nothing is run here (no scheduler). Returns the receipt's name, else GateError."""
    widened_path, _widened = widened_pass(gate_dir, sha, digest)
    records = [(p, d) for p, d in reference_records(gate_dir)
               if d.get("sha") == sha and d.get("policy_digest") == digest
               and (widened_path is None or d.get("widened") == widened_path.name)]
    matched = [p.name for p, d in records if d.get("match") is True]
    if widened_path is not None and matched:
        return matched[0]
    findings = [p.name for p, d in records if d.get("match") is False]
    if findings:
        raise GateError(f"stack {sha[:8]}: the serial reference disagrees with the widened PASS ({findings[0]}) — no tag")
    if widened_path is None:
        raise GateError(f"stack {sha[:8]}: no complete widened PASS receipt with a serial reference — no tag (a release needs "
                        f"a widened PASS and `python -m bench.local_gate reference --sha {sha}`)")
    raise GateError(f"stack {sha[:8]}: no reference receipt for {widened_path.name} — no tag (run "
                    f"`python -m bench.local_gate reference --sha {sha}`)")


# P541: a push passes a named level
def is_docs_path(path):
    return path.startswith("docs/") or ("/" not in path and path.endswith(".md"))


def is_data_path(path):
    return path.startswith("benchmark/results/")


def _git_raw(cwd, *a):
    """`git` stdout as bytes, nothing stripped (NUL-separated path lists; git paths are byte strings)."""
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True)
    if r.returncode != 0:
        raise GateError(f"git {' '.join(a)} in {cwd}: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout


def _touched(repo_dir, commit):
    """Paths a commit touches, read losslessly (`-z`, split on NUL, nothing stripped); a merge contributes its diff against
    its first parent."""
    parents = _git(repo_dir, "rev-list", "--parents", "-n", "1", commit).split()[1:]
    if len(parents) > 1:
        raw = _git_raw(repo_dir, "diff-tree", "-r", "-z", "--name-only", parents[0], commit)
    else:
        raw = _git_raw(repo_dir, "diff-tree", "-r", "-z", "--no-commit-id", "--name-only", "--root", commit)
    return [p.decode("utf-8", "surrogateescape") for p in raw.split(b"\0") if p]


def push_level(repo, repo_dir, remote, local_ref, local_sha, remote_ref, *, gate_dir, digest_for):
    """P541: (level, detail, problems) for one pushed ref update; detail = the receipt file name for `full`."""
    sha = _git(repo_dir, "rev-parse", f"{local_sha}^{{commit}}")
    local_sha = sha
    if repo == "stack" and remote_ref == EVIDENCE_REF:  # P447: the orphan data branch (no merge base with <remote>/main)
        if subprocess.run(["git", "-C", str(repo_dir), "merge-base", sha, f"{remote}/main"], capture_output=True).returncode == 0:
            return "full", "", [f"REFUSED: {repo} {sha[:8]}: pushed to {EVIDENCE_REF} shares history with {remote}/main: "
                                f"not an orphan data commit"]
        return "data-only", "", []
    commits = introduced(repo_dir, remote, sha, exclude_evidence=remote_ref != EVIDENCE_REF)
    if not commits:
        return "none-new", "", []
    paths = {p for c in commits for p in _touched(repo_dir, c)}
    if paths and repo == "stack" and all(is_data_path(p) for p in paths):
        return "data-only", "", []
    if paths and all(is_docs_path(p) for p in paths):
        return "docs-only", "", []
    try:
        name = pass_receipt(gate_dir, repo, local_sha, digest_for(repo, local_sha))
    except Exception as exc:  # v1.4: any failure computing the digest refuses this ref only
        return "full", "", [f"REFUSED: {repo} {local_sha[:8]}: cannot compute the policy digest ({type(exc).__name__}: {exc})"]
    if name and repo == "stack":
        # S27 §12 (C371 (2), option B): the gate's closure proof holds only while the protected files are unchanged between the
        # receipt's `pushed_base` and the fetched `<remote>/main` (any ref at level full; `check` has fetched by now)
        problems = push_binding_problems(repo_dir, remote, Path(gate_dir) / name, local_sha)
        if problems:
            return "full", "", problems
    if name:
        return "full", name, []
    return "full", "", [f"REFUSED: {repo} {local_sha[:8]}: no PASS gate receipt for a code push (level full required; "
                        f"run: bench.local_gate run --repo {repo} --sha {local_sha})"]


def __getattr__(name):
    if name == "PROTECTED_PUSH_PATHS":            # S27 §12: the imported constant, resolved lazily (no client import at load)
        return protected_push_paths()
    raise AttributeError(name)


def protected_push_paths():
    """S27 §12: `PROTECTED_PUSH_PATHS` — the tg1 carrier and the three plugins (`arm_specs.OC.generation_data`, the existing
    four-file constant; a test pins its equality with the closure test's paths)."""
    from bench import arm_specs
    return tuple(arm_specs.OC.generation_data)


def push_binding_problems(repo_dir, remote, receipt_path, sha):
    """S27 §12: [] when the PASS receipt DOCUMENT carries a `pushed_base` that exists in the repo and
    `git diff --no-renames --name-only <pushed_base> <remote>/main -- <PROTECTED_PUSH_PATHS>` succeeds and is empty; else the
    refusal (any git error refuses), with a regate hint."""
    hint = f"(regate against the current {remote}/main: bench.local_gate run --repo stack --sha {sha})"
    try:
        doc = json.loads(Path(receipt_path).read_text())
    except (OSError, ValueError) as exc:
        return [f"REFUSED: stack {sha[:8]}: the PASS receipt {Path(receipt_path).name} is unreadable ({type(exc).__name__}) {hint}"]
    base = doc.get("pushed_base") if isinstance(doc, dict) else None
    if not (isinstance(base, str) and re.fullmatch(r"[0-9a-f]{40}", base)):
        return [f"REFUSED: stack {sha[:8]}: the PASS receipt carries no pushed_base (the protected-path binding cannot be "
                f"checked) {hint}"]
    exists = subprocess.run(["git", "-C", str(repo_dir), "cat-file", "-e", f"{base}^{{commit}}"], capture_output=True)
    if exists.returncode:
        return [f"REFUSED: stack {sha[:8]}: the receipt's pushed_base {base[:12]} is not a commit of this repository {hint}"]
    diff = subprocess.run(["git", "-C", str(repo_dir), "diff", "--no-renames", "--name-only", base, f"{remote}/main", "--",
                           *protected_push_paths()], capture_output=True, text=True)
    if diff.returncode:
        return [f"REFUSED: stack {sha[:8]}: git diff of the protected paths failed ({diff.stderr.strip()[:200]}) {hint}"]
    moved = [p for p in diff.stdout.splitlines() if p.strip()]
    if moved:
        return [f"REFUSED: stack {sha[:8]}: {remote}/main changed protected file(s) {moved} since the gate's pushed_base "
                f"{base[:12]}: the closure proof no longer describes this push {hint}"]
    return []


def introduced(repo_dir, remote, sha, exclude_evidence=False):
    """v1.3: for a non-evidence push `exclude_evidence` leaves `refs/remotes/<remote>/evidence` out of the `--not` set."""
    ex = [f"--exclude={remote}/evidence"] if exclude_evidence else []  # git: the pattern is relative to refs/remotes/
    return _git(repo_dir, "rev-list", sha, "--not", *ex, f"--remotes={remote}").split()


def _scan(repo_dir, commits, naming=True, *, exceptions=None):
    from bench import modelnames, piicheck

    out = []
    for c in commits:
        diff = _git(repo_dir, "show", "--format=", "--unified=0", "--root", c)
        findings = [f"{c[:8]} PII: {v}" for v in piicheck.diff_violations(diff)]
        if naming:
            msg = _git(repo_dir, "show", "-s", "--format=%B", c)
            findings += [f"{c[:8]} naming: {v}" for v in modelnames.diff_violations(diff)]
            findings += [f"{c[:8]} message: {v}" for v in modelnames.message_violations(msg)]
        if exceptions is not None and c in exceptions:
            payload = json.dumps(findings, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
            if hashlib.sha256(payload).hexdigest() == exceptions[c]:
                continue
        out += findings
    return out


def pairing_problems(links, *, gate_dir, digest_for):
    """M81 (C332): the fork gitlink needs a PASS receipt (current policy) whose `paired` mlx-serve is the stack commit's own
    src/mlx-serve gitlink — the M80 pairing is checked against what the stack actually pins. No-op without both gitlinks."""
    fork, serve = links.get("src/mlx-vlm"), links.get("src/mlx-serve")
    if not fork or not serve:
        return []
    digest = digest_for(GITLINKS["src/mlx-vlm"], fork)
    for p in sorted(Path(gate_dir).glob(f"mlx-vlm-{fork}-{digest[:12]}*.json")):
        try:
            doc = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if (doc.get("verdict") == "PASS" and doc.get("sha") == fork and doc.get("policy_digest") == digest
                and (doc.get("paired") or {}).get(SIBLING) == serve):
            return []
    return [f"src/mlx-vlm {fork[:8]}: its PASS receipts are not paired with src/mlx-serve {serve[:8]} (run: bench.local_gate run "
            f"--repo mlx-vlm --sha {fork} --mlx-serve-sha {serve})"]


def gitlink_problems(links, forks, *, gate_dir, digest_for):
    out = pairing_problems(links, gate_dir=gate_dir, digest_for=digest_for)
    for path, sha in links.items():
        repo, fork = GITLINKS[path], Path(forks[path])
        if not has_pass(gate_dir, repo, sha, digest_for(repo, sha)):
            out.append(f"{path} {sha[:8]}: no PASS receipt (run: bench.local_gate run --repo {repo} --sha {sha})")
        if subprocess.run(["git", "-C", str(fork), "fetch", "--quiet", "--prune", "origin"], capture_output=True).returncode:
            out.append(f"{path}: fetch of {fork} origin failed")
            continue
        if subprocess.run(["git", "-C", str(fork), "merge-base", "--is-ancestor", sha, "origin/main"],
                          capture_output=True).returncode:
            out.append(f"{path} {sha[:8]}: not reachable from {repo} origin/main (push the fork first)")
    return out


def _gitlinks_at(repo_dir, sha):
    links, out = {}, []
    for p in GITLINKS:
        row = _git(repo_dir, "ls-tree", sha, p, check=False).split()
        if len(row) < 3 or row[1] != "commit":
            out.append(f"gitlink {p}: absent at {sha[:8]}")
        else:
            links[p] = row[2]
    return links, out


# ------------------------------------------------------------------ C425: the push level `archive` (spec s35-archive-push-level v1.2)
ARCHIVE_PREFIX = "refs/archive/"
PRE_SCRUB_ANCHOR = "c4291ea6630c2814d8765c5931af611e3fa3138f"  # the tip of archive/evidence-pre-scrub-20261202 (C420: never published)
_ARCHIVE_CAMPAIGN = re.compile(r"[a-z0-9][a-z0-9.-]*")
_ARCHIVE_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_HEX40 = re.compile(r"[0-9a-f]{40}")


def archive_name_ok(remote_ref):
    """Scope 2: exactly `refs/archive/<campaign>/<branch>`."""
    if not remote_ref.startswith(ARCHIVE_PREFIX):
        return False
    parts = remote_ref[len(ARCHIVE_PREFIX):].split("/")
    if len(parts) != 2:
        return False
    campaign, branch = parts
    if not (_ARCHIVE_CAMPAIGN.fullmatch(campaign) and _ARCHIVE_BRANCH.fullmatch(branch)):
        return False
    return all(".." not in p and not p.endswith((".lock", ".")) for p in parts)


def canonical_stack_url(url):
    """Scope 1: the push URL is exactly the canonical stack repository on host `github.com` (ssh or https)."""
    path = CANONICAL["stack"]
    forms = {f"git@github.com:{path}", f"ssh://git@github.com/{path}", f"https://github.com/{path}"}
    return isinstance(url, str) and url in forms | {f"{u}.git" for u in forms}


def _agit(cwd, *a):
    """Archive checks: git with replacement objects disabled; (rc, stdout bytes, stderr text)."""
    env = {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"}
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, env=env, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace").strip()[:300]


def _agit_text(cwd, *a):
    """`_agit` that requires exit 0 and UTF-8 output; GateError otherwise."""
    rc, out, err = _agit(cwd, *a)
    if rc != 0:
        raise GateError(f"git {' '.join(a)}: exit {rc}: {err}")
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        raise GateError(f"git {' '.join(a)}: output is not UTF-8") from None


def _archive_gitlink_warnings(repo_dir, sha, forks):
    """Scope 7: each gitlink of the pushed tip checked against its fork checkout's local `refs/remotes/origin/*`; warnings only."""
    out = []
    for path, fork_name in GITLINKS.items():
        rc, raw, _err = _agit(repo_dir, "ls-tree", sha, path)
        if rc != 0:
            out.append(f"warning: {fork_name} gitlink at {path} could not be verified")
            continue
        row = raw.decode("utf-8", "replace").split()
        if len(row) < 3 or row[1] != "commit":
            continue  # an absent gitlink is not a pin
        link = row[2]
        fork = Path((forks or {}).get(path) or Path(repo_dir).parent / fork_name)
        if not (fork / ".git").exists():
            out.append(f"warning: {fork_name} gitlink {link[:8]} could not be verified")
            continue
        rc, raw, _err = _agit(fork, "for-each-ref", "--contains", link, "--format=%(refname)", "refs/remotes/origin")
        if rc != 0:
            out.append(f"warning: {fork_name} gitlink {link[:8]} could not be verified")
        elif not raw.strip():
            out.append(f"warning: {fork_name} gitlink {link[:8]} not on its public refs")
    return out


def _archive_checks(repo, repo_dir, remote, remote_url, local_sha, remote_ref, remote_sha, forks):
    from bench import modelnames, piicheck

    head = f"REFUSED: archive {remote_ref}"
    if repo != "stack" or not canonical_stack_url(remote_url):
        return [f"{head}: archive refs are pushed only to the canonical stack repository "
                f"(github.com/{CANONICAL['stack']}, ssh or https)"], []
    if not archive_name_ok(remote_ref):
        return [f"{head}: not of the form refs/archive/<campaign>/<branch> (campaign [a-z0-9][a-z0-9.-]*, branch "
                f"[A-Za-z0-9][A-Za-z0-9._-]*, no '..', no trailing '.lock' / '.')"], []
    if local_sha == ZERO:
        return [f"{head}: a deletion (archive refs are create-only)"], []
    if remote_sha != ZERO:
        return [f"{head}: the remote ref exists ({remote_sha[:8]}): archive refs are create-only, never moved"], []
    if not _HEX40.fullmatch(local_sha):
        return [f"{head}: local sha {local_sha!r} is not a full object id"], []
    if _agit_text(repo_dir, "cat-file", "-t", local_sha).strip() != "commit":
        return [f"{head} {local_sha[:8]}: not a commit object (archive refs point at commits)"], []
    head = f"{head} {local_sha[:8]}"
    if _agit_text(repo_dir, "rev-parse", "--is-shallow-repository").strip() != "false":
        return [f"{head}: the repository is shallow (the object graph as sent cannot be proved)"], []
    for name in ("info/grafts", "shallow"):
        p = Path(_agit_text(repo_dir, "rev-parse", "--git-path", name).strip())
        if (p if p.is_absolute() else Path(repo_dir) / p).exists():
            return [f"{head}: the repository has {name} (the object graph as sent cannot be proved)"], []
    main_ref = f"refs/remotes/{remote}/main"
    rc, raw, err = _agit(repo_dir, "rev-parse", "--verify", "--quiet", f"{main_ref}^{{commit}}")
    main_sha = raw.decode("utf-8", "replace").strip()
    if rc != 0 or not _HEX40.fullmatch(main_sha):
        return [f"{head}: {main_ref} is not a commit here (exit {rc}): cannot tell what the archive exposes"], []
    rc, raw, err = _agit(repo_dir, "merge-base", local_sha, main_sha)
    if rc == 1:
        return [f"{head}: no history with {remote}/main"], []
    if rc != 0 or not _HEX40.fullmatch(raw.decode("utf-8", "replace").strip()):
        return [f"{head}: git merge-base with {remote}/main: exit {rc} ({err})"], []
    rc, _raw, _err = _agit(repo_dir, "cat-file", "-e", f"{PRE_SCRUB_ANCHOR}^{{commit}}")
    if rc != 0:
        return [f"{head}: pre-scrub anchor absent: cannot prove disjointness ({PRE_SCRUB_ANCHOR[:12]})"], []
    rc, _raw, err = _agit(repo_dir, "merge-base", local_sha, PRE_SCRUB_ANCHOR)
    if rc == 0:
        return [f"{head}: shares history with the pre-scrub lineage ({PRE_SCRUB_ANCHOR[:12]})"], []
    if rc != 1:
        return [f"{head}: git merge-base with the pre-scrub anchor: exit {rc} ({err})"], []
    rc, raw, err = _agit(repo_dir, "log", main_sha, "--format=%ae%n%ce")
    if rc != 0:
        return [f"{head}: git log {remote}/main identities: exit {rc} ({err})"], []
    identities = set(raw.splitlines())
    problems, warnings = [], []
    for c in _agit_text(repo_dir, "rev-list", local_sha, "--not", main_sha).split():
        c8 = f"{head}: commit {c[:8]}"
        if len(_agit_text(repo_dir, "rev-list", "--parents", "-n", "1", c).split()) > 2:
            problems.append(f"{c8}: a merge commit (archive scans read plain patches only)")
            continue
        rc, raw, err = _agit(repo_dir, "show", "-s", "--format=%ae%n%ce", c)
        if rc != 0:
            raise GateError(f"git show -s {c[:8]}: exit {rc}: {err}")
        if any(e not in identities for e in raw.split(b"\n")[:2]):
            problems.append(f"{c8}: author or committer email not among the identities on {remote}/main's history")
        stat = _agit(repo_dir, "diff-tree", "-r", "-z", "--root", "--no-commit-id", "--no-renames", "--no-ext-diff",
                     "--no-textconv", "--numstat", "--diff-filter=d", c)
        if stat[0] != 0:
            raise GateError(f"git diff-tree --numstat {c[:8]}: exit {stat[0]}: {stat[2]}")
        if any(e.startswith(b"-\t-\t") for e in stat[1].split(b"\0")):
            problems.append(f"{c8}: adds or modifies a binary file (archive scans read text patches only)")
        rc, raw_names, err = _agit(repo_dir, "diff-tree", "-r", "-z", "--root", "--no-commit-id", "--no-renames",
                                   "--name-only", c)  # lossless; with --no-renames a rename is its delete + its add
        if rc != 0:
            raise GateError(f"git diff-tree -z --name-only {c[:8]}: exit {rc}: {err}")
        if any(b <= 0x20 or b >= 0x7F for p in raw_names.split(b"\0") for b in p):
            problems.append(f"{c8}: touches a path with whitespace, a control or a non-ASCII character (archive scans read "
                            f"plain ASCII paths only)")
        names = _agit_text(repo_dir, "-c", "core.quotePath=true", "diff-tree", "-r", "--root", "--no-commit-id",
                           "--no-renames", "--name-only", c)
        if any(n.startswith('"') for n in names.splitlines()):
            problems.append(f"{c8}: touches a path git quotes (archive scans read unquoted paths only)")
        patch = _agit_text(repo_dir, "-c", "core.quotePath=true", "show", "--format=", "--unified=0", "--root", "--no-color",
                           "--no-ext-diff", "--no-textconv", "--no-renames", "--submodule=short", "--src-prefix=a/",
                           "--dst-prefix=b/", c).strip()
        msg = _agit_text(repo_dir, "show", "-s", "--format=%B", c).strip()
        problems += [f"{c8} PII: {v}" for v in piicheck.diff_violations(patch)]
        problems += [f"{c8} PII (message): {v}" for i, raw_line in enumerate(msg.splitlines(), start=1)
                     for v in piicheck.commit_violations(raw_line, path="COMMIT_MSG", line=i)]
        warnings += [f"warning: archive {remote_ref} {c[:8]} naming: {v}" for v in modelnames.diff_violations(patch)]
        warnings += [f"warning: archive {remote_ref} {c[:8]} message: {v}" for v in modelnames.message_violations(msg)]
    warnings += _archive_gitlink_warnings(repo_dir, local_sha, forks)
    return problems, warnings


def archive_problems(repo, repo_dir, remote, remote_url, local_sha, remote_ref, remote_sha, *, forks=None):
    """C425 scope 1–7: (problems, warnings) for one hook line whose remote ref is under `refs/archive/`; raw shas (never peeled),
    replacement objects disabled; any uncertain fact (a git error, unreadable output) refuses."""
    try:
        return _archive_checks(repo, repo_dir, remote, remote_url, local_sha, remote_ref, remote_sha, forks)
    except Exception as exc:  # fail closed: a git error or an unexpected state refuses this ref
        return [f"REFUSED: archive {remote_ref}: cannot check ({type(exc).__name__}: {exc})"[:600]], []


def hook_lines(text):
    """C425 (Sol P9): pre-push stdin rows. Rows are split on `\\n` only; a row naming `refs/archive/` is kept whole (parsed
    literally by `check_lines`); any other row gets today's `str.splitlines()` handling unchanged."""
    out = []
    for row in text.split("\n"):
        out += [row] if ARCHIVE_PREFIX in row else row.splitlines()
    return out


def _hook_stdin():
    """The hook's stdin as text, decoded as `sys.stdin` decodes it but without newline translation."""
    buf = getattr(sys.stdin, "buffer", None)
    if buf is None:
        return sys.stdin.read()
    return buf.read().decode(sys.stdin.encoding or "utf-8", sys.stdin.errors or "strict")


def check_lines(repo, repo_dir, remote, lines, *, gate_dir, digest_for, forks=None, levels=None, remote_url=None):
    """P541: every pushed ref (branch, or fork tag) passes a level (`push_level`, which also owns the P447 evidence orphan
    rule) and the per-commit scans; a stack TAG must be SemVer `vX.Y.Z` and carries the release rule (P448: PASS receipt for
    the tagged commit under the current policy + both gitlinks' receipts and reachability). `levels`, when a list, receives
    one `level: …` line per ref that has no problem at all (level or scan). C425: a line whose remote ref is under
    `refs/archive/` goes to `archive_problems` only (level `archive`; its `warning: …` lines follow in `levels`)."""
    if subprocess.run(["git", "-C", str(repo_dir), "fetch", "--quiet", "--prune", remote], capture_output=True).returncode:
        return [f"git fetch --prune {remote} failed: cannot tell what is new (refused)"]
    out = []
    for line in lines:
        if ARCHIVE_PREFIX in line:  # C425 (Sol P9): git's literal protocol, four fields split on single ASCII spaces
            parts = line.split(" ")
            if len(parts) != 4 or not all(parts):
                out.append(f"REFUSED: archive {line[:200]!r}: a hook row naming {ARCHIVE_PREFIX} that is not exactly four "
                           f"fields separated by single ASCII spaces")
                continue
        else:
            parts = line.split()
            if len(parts) != 4:
                continue
        local_ref, local_sha, remote_ref, remote_sha = parts
        if remote_ref.startswith(ARCHIVE_PREFIX):  # C425: first, raw shas, the archive checks and nothing else
            problems, warnings = archive_problems(repo, repo_dir, remote, remote_url, local_sha, remote_ref, remote_sha,
                                                  forks=forks)
            out += problems
            if levels is not None:
                if not problems:
                    levels.append(f"level: archive {remote_ref} {local_sha[:8]}")
                levels += warnings
            continue
        if local_sha == ZERO:
            continue
        sha = _git(repo_dir, "rev-parse", f"{local_sha}^{{commit}}")
        ref_out, shown = [], None
        evidence = repo == "stack" and remote_ref == EVIDENCE_REF  # P447: data — PII only
        exceptions = None
        if repo == "mlx-vlm" and remote == "origin" and remote_url in MLX_VLM_ORIGIN_URLS:  # C470: every origin ref
            exceptions = {**MLX_VLM_UPSTREAM_SCAN_EXCEPTIONS, **MLX_VLM_FORK_SCAN_EXCEPTIONS}
        elif repo == "stack" and remote == "origin" and identity(remote_url) == "stack":
            exceptions = STACK_SCAN_EXCEPTIONS
        ref_out += _scan(repo_dir, introduced(repo_dir, remote, sha, exclude_evidence=remote_ref != EVIDENCE_REF),
                         naming=not evidence, exceptions=exceptions)
        if repo == "stack" and remote_ref.startswith("refs/tags/"):
            name = remote_ref[len("refs/tags/"):]
            if not SEMVER_TAG.match(name):
                ref_out.append(f"tag {name}: a stack tag must be SemVer vMAJOR.MINOR.PATCH (refused)")
            else:
                if not has_pass(gate_dir, repo, sha, digest_for(repo, sha)):
                    ref_out.append(f"tag {name} {sha[:8]}: no PASS release receipt under the current gate policy "
                                   f"(run: bench.local_gate release --version {name[1:]})")
                links, missing = _gitlinks_at(repo_dir, sha)
                ref_out += missing
                if links:
                    ref_out += gitlink_problems(links, forks or {p: Path(repo_dir).parent / r for p, r in GITLINKS.items()},
                                                gate_dir=gate_dir, digest_for=digest_for)
        else:
            level, detail, problems = push_level(repo, repo_dir, remote, local_ref, sha, remote_ref, gate_dir=gate_dir,
                                                 digest_for=digest_for)
            ref_out += problems
            if repo == "stack" and not evidence and any(  # M81: a push that changes a gitlink re-checks the pairing
                    p in GITLINKS for c in introduced(repo_dir, remote, sha, exclude_evidence=True)
                    for p in _touched(repo_dir, c)):
                links, missing = _gitlinks_at(repo_dir, sha)  # a deleted gitlink fails closed (cold read, GLM)
                ref_out += missing + pairing_problems(links, gate_dir=gate_dir, digest_for=digest_for)
            shown = f"full (receipt {detail})" if level == "full" else level
        out += ref_out
        if shown and not ref_out and levels is not None:
            levels.append(f"level: {shown} {remote_ref} {sha[:8]}")
    return out


def _semver(text):
    m = SEMVER_TAG.match(text if text.startswith("v") else "v" + text)
    return tuple(int(x) for x in m.groups()) if m else None


def release(version, pins, *, existing_tags, gate, has_pass, reachable, busy, make_tag):
    """P448: qualify the stack commit + its exact fork pins, then tag `v<version>` (the push stays the operator's)."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version or ""):
        raise GateError(f"version {version!r} is not MAJOR.MINOR.PATCH")
    newest = max((v for v in (_semver(t) for t in existing_tags) if v), default=None)
    if newest and _semver(version) <= newest:
        raise GateError(f"version {version} is not above the newest tag v{'.'.join(map(str, newest))}")
    if busy():
        raise GateError("box busy: " + "; ".join(busy())[:400])
    receipts = {}
    for repo in ("stack", "mlx-vlm", "mlx-serve"):
        sha = pins[repo]
        if has_pass(repo, sha):
            receipts[repo] = "existing PASS receipt"
            continue
        path, verdict = gate(repo, sha)
        if verdict != "PASS":
            raise GateError(f"{repo} {sha[:8]} gate {verdict} ({path}) — no tag")
        receipts[repo] = str(path)
    for repo in ("mlx-vlm", "mlx-serve"):
        if not reachable(repo, pins[repo]):
            raise GateError(f"{repo} {pins[repo][:8]} is not on its origin/main (push the fork first) — no tag")
    tag = f"v{version}"
    msg = "\n".join([f"release {tag}", ""] + [f"{r}: {pins[r]}  receipt: {receipts[r]}" for r in ("stack", "mlx-vlm", "mlx-serve")])
    make_tag(tag, msg)
    return dict(verdict="PASS", tag=tag, pins=pins, receipts=receipts)


# ------------------------------------------------------------------ shims
PRE_PUSH = """#!/usr/bin/env bash
# P434 machine-local pre-push shim (written by `bench.local_gate install-hooks`; never branch-controlled).
set -uo pipefail
STACK_REPO="${{STACK_REPO:-{stack}}}"
GATE_MIN_COMMIT={min_commit}
TOP="$(git rev-parse --show-toplevel)" || exit 1
# git exports GIT_DIR & co. to hooks (the PUSHING repo); every later git call names its repo explicitly
unset $(git rev-parse --local-env-vars)
if ! git -C "$STACK_REPO" merge-base --is-ancestor "$GATE_MIN_COMMIT" HEAD 2>/dev/null; then
  echo "[pre-push] REFUSED: the stack checkout does not contain GATE_MIN_COMMIT $GATE_MIN_COMMIT (an older gate)" >&2
  exit 1
fi
PYTHONPATH="$STACK_REPO/benchmark" "$STACK_REPO/.venv-bench/bin/python" -m bench.local_gate check --repo-dir "$TOP" "$@"
"""
DELEGATE = """#!/usr/bin/env bash
# P434 shim: run the repository's own `githooks/{name}` when it has one (the stack's naming / PII hooks), else pass.
TOP="$(git rev-parse --show-toplevel)" || exit 1
[ -x "$TOP/githooks/{name}" ] && exec "$TOP/githooks/{name}" "$@"
exit 0
"""


def write_shims(hooks_dir, *, stack_repo, min_commit):
    d = Path(hooks_dir)
    d.mkdir(parents=True, exist_ok=True)
    for name, text in (("pre-push", PRE_PUSH.format(stack=stack_repo, min_commit=min_commit)),
                       ("pre-commit", DELEGATE.format(name="pre-commit")), ("commit-msg", DELEGATE.format(name="commit-msg"))):
        p = d / name
        p.write_text(text)
        p.chmod(0o755)
    return d


def install_hooks(stack_repo):
    stack_repo = Path(stack_repo).resolve()
    hooks = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mlx_local_stack" / "hooks"
    write_shims(hooks, stack_repo=stack_repo, min_commit=_git(stack_repo, "rev-parse", "HEAD"))
    for repo_dir, repo in ((stack_repo, "stack"), (stack_repo.parent / "mlx-vlm", "mlx-vlm"),
                           (stack_repo.parent / "mlx-serve", "mlx-serve")):
        if identity(_git(repo_dir, "remote", "get-url", "origin")) != repo:
            raise GateError(f"{repo_dir}: origin is not the canonical {repo}")
        _git(repo_dir, "config", "core.hooksPath", str(hooks))
    return hooks


# ------------------------------------------------------------------ CLI
def _baselines():
    return Path(__file__).resolve().parents[1] / "gate"


def _stack_repo():
    return Path(__file__).resolve().parents[2]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--repo", required=True, choices=sorted(CANONICAL))
    r.add_argument("--sha", default="HEAD")
    r.add_argument("--mlx-serve-sha", default=None,
                   help="mlx-vlm only: the ../mlx-serve commit to pair with (default: the stack HEAD's src/mlx-serve gitlink)")
    c = sub.add_parser("check")
    c.add_argument("--repo-dir", required=True)
    c.add_argument("remote")
    c.add_argument("url", nargs="?")
    sub.add_parser("install-hooks")
    rel = sub.add_parser("release")
    rel.add_argument("--version", required=True, help="MAJOR.MINOR.PATCH (the tag is v<version>, on the stack HEAD)")
    ref = sub.add_parser("reference", help="S37-P49 / C439: the scheduled serial reference of a widened stack PASS (at each "
                                           "release, and weekly otherwise)")
    ref.add_argument("--sha", default="HEAD", help="a stack commit holding a widened PASS receipt under the current policy")
    args = ap.parse_args(argv)
    stack = _stack_repo()
    lock = None
    try:
        if args.cmd == "install-hooks":
            print(install_hooks(stack))
            return 0
        if args.cmd == "check" and identity(_git(args.repo_dir, "remote", "get-url", "origin", check=False)) is None:
            print(f"[pre-push] REFUSED: unknown origin for {args.repo_dir}", file=sys.stderr)
            return 1
        gate_dir = Path(_workdir()) / "gate"
        if args.cmd in ("run", "release", "reference"):   # B2 spec 9: a test window excludes the Wave-2 sequencer and its legs
            lock = _hold_running(Path(_workdir()))
        live = {"stack": stack, "mlx-vlm": stack.parent / "mlx-vlm", "mlx-serve": stack.parent / "mlx-serve"}

        if args.cmd == "reference":
            sha = _git(stack, "rev-parse", f"{args.sha}^{{commit}}")
            path, record = reference(sha, live=stack, gate_dir=gate_dir, baselines=_baselines(),
                                     digest=digest_for("stack", sha, stack, _baselines()))
            print(json.dumps({k: record.get(k) for k in ("sha", "widened", "serial", "serial_verdict", "match", "differences",
                                                         "finding")}, indent=1), f"\n{path}")
            if record.get("finding"):
                print(f"[local_gate] FINDING {record['finding']['id']}: {len(record['finding']['modules'])} module(s) added to "
                      f"the quarantine list {record['finding']['quarantine']} (they run serial until re-audited)",
                      file=sys.stderr)
            return 0 if record.get("match") is True else 1
        if args.cmd == "release":
            if _git(stack, "status", "--porcelain", "--untracked-files=no"):
                raise GateError("the stack checkout has uncommitted tracked changes")
            head = _git(stack, "rev-parse", "HEAD")
            pins = dict(stack=head, **{repo: _git(stack, "ls-tree", head, p).split()[2] for p, repo in GITLINKS.items()})

            def stack_reference(sha):    # C439: a reference receipt (match) for the exact stack commit, else no tag
                return require_reference(gate_dir, sha, digest_for("stack", sha, stack, _baselines()))

            def gate(repo, sha):
                path = run(repo, sha, live=live[repo], gate_dir=gate_dir, baselines=_baselines())
                verdict = json.loads(Path(path).read_text())["verdict"]
                if repo == "stack" and verdict == "PASS":
                    stack_reference(sha)
                return path, verdict

            def release_has_pass(repo, sha):
                if not has_pass(gate_dir, repo, sha, digest_for(repo, sha, live[repo], _baselines())):
                    return False
                if repo == "stack":
                    stack_reference(sha)
                return True

            def reachable(repo, sha):
                fork = live[repo]
                return (subprocess.run(["git", "-C", str(fork), "fetch", "--quiet", "--prune", "origin"], capture_output=True)
                        .returncode == 0 and subprocess.run(["git", "-C", str(fork), "merge-base", "--is-ancestor", sha,
                                                             "origin/main"], capture_output=True).returncode == 0)

            out = release(args.version, pins, existing_tags=_git(stack, "tag", "-l", "v*").split(), gate=gate,
                          has_pass=release_has_pass, reachable=reachable, busy=_real_busy,
                          make_tag=lambda name, msg: _git(stack, "tag", "-a", name, "-m", msg, head))
            print(json.dumps(out, indent=1))
            return 0
        if args.cmd == "run":
            path = run(args.repo, args.sha, live=live[args.repo], gate_dir=gate_dir, baselines=_baselines(),
                       mlx_serve_sha=args.mlx_serve_sha)
            doc = json.loads(path.read_text())
            print(json.dumps({k: doc.get(k) for k in ("repo", "sha", "verdict", "problems")}, indent=1), f"\n{path}")
            return 0 if doc["verdict"] == "PASS" else 1
        repo = identity(_git(args.repo_dir, "remote", "get-url", "origin"))
        levels = []
        problems = check_lines(repo, args.repo_dir, args.remote, hook_lines(_hook_stdin()), gate_dir=gate_dir,
                               digest_for=lambda rp, sha: digest_for(rp, sha, live[rp], _baselines()), levels=levels,
                               remote_url=args.url)
    except GateError as exc:
        print(f"[local_gate] REFUSED: {exc}", file=sys.stderr)
        return 1
    finally:
        if lock is not None:
            lock.release()
    for lv in levels:
        print(f"[pre-push] {lv}", file=sys.stderr)
    for p in problems:
        print(f"[pre-push] {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
