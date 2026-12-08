"""S31-P6 / S34-P3: the A8 v8 erratum validator — a leaf module (imports `p426_hooks` only), so `p426_plan` can validate
the erratum without importing `p426_verify` (whose import closure reaches the tg2 freeze, `host_env` and the tg2 Gradle home
and would put them in tg1's campaign core). `p426_verify` re-exports every name."""
from __future__ import annotations

import re

from bench import p426_hooks as ph

A8_ERRATUM_KIND = "v8_erratum"
A8_ERRATUM_FIELDS = ("grader_image_id",)                 # S31-P6: the only correctable v8 field
A8_ERRATUM_KEYS = ("kind", "v8_sha256", "field", "declared", "corrected", "reason", "ruling", "evidence", "sha256")
A8_ERRATUM_IMAGE_RE = re.compile(r"sha256:[0-9a-f]{64}")


def _nonempty_str(v):
    return isinstance(v, str) and bool(v.strip())


def a8_v8_erratum_problems(doc, v8):
    """S31-P6: why `doc` is not a valid sealed erratum of the v8 record `v8` — [] when it is."""
    if not isinstance(doc, dict):
        return ["is not a JSON object"]
    problems = []
    missing = [k for k in A8_ERRATUM_KEYS if k not in doc]
    extra = sorted(k for k in doc if k not in A8_ERRATUM_KEYS)
    if missing:
        problems.append(f"missing key(s) {missing}")
    if extra:
        problems.append(f"extra key(s) {extra}")
    if not ph.sealed_ok(doc):
        problems.append("does not verify as a sealed record (sha256)")
    if doc.get("kind") != A8_ERRATUM_KIND:
        problems.append(f"kind {doc.get('kind')!r} != {A8_ERRATUM_KIND!r}")
    v8_sha = v8.get("sha256") if isinstance(v8, dict) else None
    if not (isinstance(v8_sha, str) and doc.get("v8_sha256") == v8_sha):
        problems.append(f"v8_sha256 {str(doc.get('v8_sha256'))[:16]!r} != the v8 record's sha256 {str(v8_sha)[:16]!r}")
    field = doc.get("field")
    if field not in A8_ERRATUM_FIELDS:
        problems.append(f"field {field!r} is not correctable (only {list(A8_ERRATUM_FIELDS)})")
    declared, corrected = doc.get("declared"), doc.get("corrected")
    for key, val in (("declared", declared), ("corrected", corrected)):
        if not (isinstance(val, str) and A8_ERRATUM_IMAGE_RE.fullmatch(val)):
            problems.append(f"{key} {str(val)[:80]!r} is not a full lowercase sha256:<64 hex>")
    if field in A8_ERRATUM_FIELDS and isinstance(v8, dict) and declared != v8.get(field):
        problems.append(f"declared {str(declared)[:24]!r} != the v8 record's {field} {str(v8.get(field))[:24]!r}")
    if corrected == declared:
        problems.append("corrected == declared")
    for key in ("reason", "ruling"):
        if not _nonempty_str(doc.get(key)):
            problems.append(f"{key} is not a non-empty string")
    ev = doc.get("evidence")
    if not (isinstance(ev, list) and ev and all(_nonempty_str(e) for e in ev)):
        problems.append("evidence is not a non-empty list of non-empty strings")
    return problems
