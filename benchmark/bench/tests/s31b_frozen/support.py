"""Shared fixtures of the S31-P6 suite: a temp copy of the REAL C397-identity A8 records (hard links; every edit replaces the
file, never writes through a link), the erratum builder, and the manifest mutators. The real records are never modified."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from bench import p426_hooks as ph
from bench import p426_verify as V

BENCH = Path(__file__).resolve().parents[3]
REPO = BENCH.parent
M76 = BENCH / "results" / "m76"
REAL_TG2 = M76 / "wave2.tg2"
ERRATUM_REL = "m76/wave2.tg2/run/v8_erratum.json"          # rows-root relative, as B8-A8's `inputs` key it
_SCRATCH_ERRATUM = REPO / ".s31b-material" / "v8_erratum.json"
MATERIAL_ERRATUM = _SCRATCH_ERRATUM if _SCRATCH_ERRATUM.is_file() else REPO / "benchmark/results" / ERRATUM_REL   # S31: as committed

DECLARED = "sha256:98559f41e4c63683d1154253ebe09050264d35e42a8bbb3b15b2e52bea21bf44"     # the v8 record's mis-entered value
CORRECTED = "sha256:6ed3b12a7b96b9ba3590e073e1f156045cba35314f3fd0fb428f8376852a60b1"    # what every leg manifest records
OTHER = "sha256:" + "a" * 64
SESSIONS = ("pilot", "s1", "s2", "reload")
ARMS = ("n16", "x")

real_present = (REAL_TG2 / "run" / "v8_base.json").is_file() and (M76 / "B8.json").is_file()
DROP = object()                                          # an override value meaning "remove this key"


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha_bytes(Path(path).read_bytes())


def link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def rewrite(path, data):
    """Replace `path` with `data` (bytes or a JSON-able doc) without writing through a hard link."""
    path = Path(path)
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else (json.dumps(data, sort_keys=True, indent=1) + "\n").encode())


class World:
    """`<tmp>/benchmark/results/m76/{wave2.tg2,B8.json}` — the layout B8-A8 reads. Any erratum already published beside the
    real v8 is NOT copied: every world starts without one."""

    def __init__(self, tmp_path):
        self.rows = Path(tmp_path) / "benchmark" / "results"
        self.m76 = self.rows / "m76"
        self.tg2 = self.m76 / "wave2.tg2"
        self.m76.mkdir(parents=True)
        shutil.copytree(REAL_TG2, self.tg2, copy_function=link_or_copy,
                        ignore=shutil.ignore_patterns("README.md", "v8_erratum.json"))
        link_or_copy(M76 / "B8.json", self.m76 / "B8.json")

    @property
    def v8_path(self):
        return self.tg2 / "run" / "v8_base.json"

    @property
    def erratum_path(self):
        return self.tg2 / "run" / "v8_erratum.json"

    def v8(self):
        return json.loads(self.v8_path.read_text())

    def b8_sha(self):
        return sha_file(self.m76 / "B8.json")

    def build(self):
        return V.verify_a8_kv(self.m76, self.b8_sha())

    # -- the erratum
    def erratum_body(self, **over):
        """The designer's erratum for this world's v8, with `over` applied (DROP removes a key); unsealed."""
        v8 = self.v8()
        body = dict(kind="v8_erratum", v8_sha256=v8["sha256"], field="grader_image_id", declared=v8["grader_image_id"],
                    corrected=CORRECTED, reason="the v8 copied the tg2 grader's id from the hand-written build inputs",
                    ruling="S31-P6 (designer)", evidence=["rehearsal manifest records " + CORRECTED,
                                                          "every decider leg manifest records " + CORRECTED])
        for k, v in over.items():
            if v is DROP:
                body.pop(k, None)
            else:
                body[k] = v
        return body

    def put_erratum(self, **over):
        """Write `run/v8_erratum.json`, sealed over `over`'s content. An explicit `sha256` in `over` is written as given (a wrong
        seal; DROP = no seal at all)."""
        explicit = "sha256" in over
        body = self.erratum_body(**over)
        doc = body if explicit else ph.seal(body)
        rewrite(self.erratum_path, doc)
        return doc

    def put_erratum_bytes(self, data):
        rewrite(self.erratum_path, data)

    # -- the legs
    def manifests(self, session, arm):
        att = self.tg2 / f"tg2-m76-{arm}-{session}.a1" / session
        files = sorted(att.glob("*.manifest.json"))
        assert files, att
        return files

    def mutate_manifest(self, path, dotted, value=DROP):
        doc = json.loads(Path(path).read_text())
        node = doc
        *head, last = dotted.split(".")
        for k in head:
            node = node[k]
        if value is DROP:
            node.pop(last, None)
        else:
            node[last] = value
        rewrite(path, doc)
        return path


GRADER_PATH = "runtime.policy.toolchain.grader_image_id"


def pair_of(doc, session):
    return {p["pair"]: p for p in doc["pairs"]}[session]


def r36(pair, *needles):
    """The pair's rule 3.6 reasons that mention every needle."""
    return [r for r in pair["reasons"] if "rule 3.6" in r and all(n in r for n in needles)]


def grader_reasons(pair):
    return r36(pair, "grader_image_id")
