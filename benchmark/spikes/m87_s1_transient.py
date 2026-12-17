"""M87 stage 1 I1 -- the conversion transient (criterion 2) and the same-checkpoint identity (criterion 3(b)), in-process,
on the stage 1 fork (`PYTHONPATH=<the m87/s1 mlx-vlm fork>`), V (`Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed`) loaded from its
registry settings (TQ4 KV, `tq4_attention m72_v1` with `exact_verify_below 65536`, MTP drafter) and, for the second layout, the
same weights with a native-fp16 KV layout. Spec `m87-s1 measure` v0.2 §I1.

Order (`run`): (0) the allocator calibration on the pinned MLX BEFORE any weights load -- a known-value allocate / reset /
free / clear sequence (A2a: a reset peak reads 0 and an allocation raises it to the ABSOLUTE active bytes; a free moves bytes
to the allocator cache; a clear empties it) and a resident spike invisible at both window edges that the threshold readout
(`MemoryWindows`' `resident_bound`, the field I3 gates) must catch; a failing calibration stops the run (VOID, rc 5): the
readout is redefined before the run, I3's gate is void. (1) Per cell (layout tq4 / fp16 x boundary ~32K / 128K / 255K): a
real prefill of the frozen prompt into a full-floor slot (262 144 tokens), the master compact checkpoint (today's
`_clone_prompt_cache_for_apc(..., compact=True)`: an independent materialised hybrid checkpoint -- KV, recurrent state and
metadata at the cut; separate prefills per cut), the slot released; per-layer bytes computed BY THIS INSTRUMENT from the
cache objects (every reachable array's nbytes, never the candidate's allowance). (2) The known positive first: today's
whole-cache restore `_clone_prompt_cache_for_apc(copy, min_capacity_tokens=262144)`, the source retained through clone and
evaluation and unlinked inside the window, same readout; if its peak does not exceed the expansion bound by more than half the
summed source layers the instrument is VOID and the run stops (rc 5). (3) The four served conversions through the pool's
served path (`SerialSlotPool.compact_slot` / `SerialSlotPool._expand`, inside `begin_request` / `MemoryWindows` as a request
runs them), each on copies made outside the window: compaction with release; expansion of the parked entry it produced;
scope 2's compaction that keeps the slot; expansion of an interior checkpoint. After each window: `gc` + `mx.clear_cache()`,
the active drop and the expected ownership (which objects still hold the source). (4) 3(b) at the tq4 ~128K cut: OLD code
(the whole-cache clone) and NEW code (the pool's expansion of a parked copy) each restore an independent copy of the master;
used packed KV, recurrent state, metadata, offsets and floor compared tensor for tensor; then one continuation per restore
with deployed sampling, the same seed and MTP engaged: TOKEN IDS compared.

v0.2.5: the known positive counts only from one completed, fenced restore window with its source released inside it
(weak references, `source_released`); otherwise the cell is INCONCLUSIVE and its trials are not judged. A failed fence on a
trial is INCONCLUSIVE (a measurement failure; nothing derived from that window judged). The calibration's threshold readout
must reach start total + cache limit + spike - tol. 3(b) compares tensors bitwise (byte views), both continuations run the
shipped generator (recorded per leg), and before any GPU work `run` proves the OLD reference (`_clone_prompt_cache_for_apc`
and every function / class / constant it reaches inside mlx_vlm) source-identical to the OLD pin (AST segments of the loaded
code vs `git show <OLD pin>:<path>` from the submodule's object store; the compared set and its digest recorded under
`old_reference`), else it refuses (rc 2); `analyze` holds 3(b) INCONCLUSIVE without that proof.

v0.2.6: the proof resolves every reached name at both pins (OLD's own module bindings included; a binding that differs or
cannot be resolved refuses) and walks the shipped cache types (`REFERENCE_STARTS`) explicitly; `analyze` checks the proof
before 3(b) is graded (a structural difference without a holding proof is INCONCLUSIVE, not FAIL); each continuation leg
records its MTP counters from `mlx_vlm.speculative.common.speculative_stats_*` (`unavailable` when not exposed), and a leg
with zero accepted drafts is INCONCLUSIVE.

Verdict (`analyze`, pure), M = 64 MiB, per spec criterion 2:
  expansion of a parked entry   peak <= end_active + largest released layer + M;  end - start <= sum(floor_i - compact_i) + M
  compaction (release)          peak <= start_active + largest allocated layer + M; start - end >= sum(floor_i - compact_i) - M
  keeps its source (interior expansion; scope-2 compaction)
                                peak <= end_active + largest allocated layer + M;  end - start <= destination bytes + M
  every kind                    after the window and mx.clear_cache(): active falls by at most M; ownership as expected
VOID: calibration not PASS, or a known positive not exceeding its bound by > half the summed source layers. FAIL: any bound,
drop or ownership violation, a failed conversion (incl. one that returned nothing), a 3(b) structural difference (never
dropped, whatever the ids), 3(b) continuation ids that differ, or that are missing on a completed run (incl. a NEW expansion
that returned nothing). INCONCLUSIVE: a missing cell (incl. a subset smoke), a failed fence, an incomplete run, 3(b) not
recorded (an instrument fault before the comparison).

  PYTHONPATH=<m87/s1 fork> .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py freeze --proof <served proof.json>
      --out <fixtures.json>
  PYTHONPATH=<m87/s1 fork> .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py run --proof <p> --fixtures <f>
      --out <run.json> [--layouts tq4,fp16] [--boundaries 32k,128k,255k]
  .venv-bench/bin/python benchmark/spikes/m87_s1_transient.py analyze --fixtures <f> --run <run.json> --out <verdict.json>

Exit codes. freeze: 0 written; 2 refused. run: 0 complete; 5 VOID (calibration failed or a known positive void: the run
stopped, the record says where); 1 aborted mid-run (-> <out>.aborted.json); 2 refused before any GPU work (out exists, the
fork is not the proof's new mlx-vlm pin, fixtures invalid). analyze: 0 PASS; 3 FAIL; 4 INCONCLUSIVE; 5 VOID; 2 refused.

Values chosen here: boundaries 32 768 / 131 072 / 255 000 templated tokens (the checkpoint holds all but the last prompt token,
fed as the continuation's first input); SEED 8710 (prompt slices), CONT_SEED 8711, CONT_TOKENS 256; the 3(b) cut tq4 / 128k;
calibration KNOWN 256 MiB, SPIKE 1 GiB, tolerance 16 MiB; MLX memory limit 100 GiB, cache limit 4 GiB outside windows (the
pool holds it at its 1 GiB reserve inside, as served); the pool limit 100 GiB (the bounds are relative, never the threshold).
"""
from __future__ import annotations

import argparse
import gc
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bench.s34_carry_over import Refused, canon, sha256_bytes, sha256_file  # noqa: E402

# Follow-up 9b (as I2 / I3): the instrument's identity is the code this process loaded, hashed once at import
SCRIPT_SHA256 = sha256_bytes(Path(__file__).read_bytes())

MIB = 1 << 20
M = 64 * MIB
CAP = 262_144
BOUNDARIES = {"32k": 32_768, "128k": 131_072, "255k": 255_000}
LAYOUTS = ("tq4", "fp16")
KINDS = ("compact_release", "expand_parked", "compact_keep", "expand_interior")
KIND_PATH = {"compact_release": "SerialSlotPool.compact_slot(release=True)", "compact_keep":
             "SerialSlotPool.compact_slot(release=False)", "expand_parked": "SerialSlotPool._expand (parked: moved)",
             "expand_interior": "SerialSlotPool._expand (interior checkpoint: copied)"}
KIND_WINDOW = {"compact_release": "compact", "compact_keep": "compact", "expand_parked": "restore",
               "expand_interior": "restore"}
EXPECTED_OWNERSHIP = {"compact_release": {"slot_in_pool": False, "slot_cache_none": True, "parked_present": True},
                      "compact_keep": {"slot_in_pool": True, "slot_cache_none": False, "parked_present": True},
                      "expand_parked": {"entry_in_store": False, "entry_layers_empty": True},
                      "expand_interior": {"entry_in_store": True, "entry_layers_intact": True}}
SEED, CONT_SEED, CONT_TOKENS = 8710, 8711, 256
ID_CELL = ("tq4", "128k")
KNOWN, SPIKE, TOL = 256 * MIB, 1 << 30, 16 * MIB
MEMORY_LIMIT, CACHE_LIMIT = 100 << 30, 4 << 30
EXTRA_HASH = 0x87
SCHEMA_FIXTURES = "m87-s1-i1-fixtures/1"
SCHEMA_RUN = "m87-s1-i1-run/1"
SCHEMA_VERDICT = "m87-s1-i1-verdict/1"
TOKENIZER = "caslca/Qwen3.8-27B-Fable-Distill-OptiQ-4.5bpw-mixed"
EXIT_PASS, EXIT_ABORT, EXIT_REFUSED, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_VOID = 0, 1, 2, 3, 4, 5
VERDICT_RC = {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_INCONCLUSIVE, "VOID": EXIT_VOID}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def write_new(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x") as f:
        f.write(json.dumps(doc, indent=1) + "\n")


def load_json_sha(path) -> tuple[dict, str]:
    raw = Path(path).read_bytes()
    return json.loads(raw), sha256_bytes(raw)


def combine(vs) -> str:
    vs = list(vs)
    return "VOID" if "VOID" in vs else "FAIL" if "FAIL" in vs else "INCONCLUSIVE" if "INCONCLUSIVE" in vs else "PASS"


# ============================================================================================ pure: sizes and equality
def is_array(v) -> bool:
    """An array-like leaf (mx.array, or a test fake): has `nbytes`, `dtype` and `shape`."""
    return hasattr(v, "nbytes") and hasattr(v, "dtype") and hasattr(v, "shape") and not isinstance(v, type)


def _children(v):
    if isinstance(v, dict):
        return list(v.items())
    if isinstance(v, (list, tuple)):
        return list(enumerate(v))
    if hasattr(v, "__dict__") and not isinstance(v, type):
        return [(k, x) for k, x in vars(v).items() if not k.startswith("__") and not callable(x)]
    slots = getattr(type(v), "__slots__", ())
    return [(k, getattr(v, k)) for k in ([slots] if isinstance(slots, str) else slots) if hasattr(v, k)]


def array_bytes(obj, seen: set | None = None) -> int:
    """Every distinct array reachable from `obj` (lists, tuples, dicts, object attributes): the sum of their nbytes. The
    instrument's own sizing of a cache layer, independent of the candidate's `cache_nbytes`."""
    seen = set() if seen is None else seen
    if id(obj) in seen or obj is None or isinstance(obj, (str, bytes, int, float, bool)):
        return 0
    seen.add(id(obj))
    if is_array(obj):
        return int(obj.nbytes)
    return sum(array_bytes(x, seen) for _, x in _children(obj))


def layer_bytes(layers) -> list:
    return [array_bytes(x) for x in layers]


def deep_diff(a, b, eq, *, used=None, path="", out=None, seen=None, offset=None) -> list:
    """Structural / tensor differences between two restored caches. Arrays: dtype, shape (the floor) and `eq` (bytes); a
    difference only beyond the used rows (`used(a, b, offset)` True) is a tail difference, reported, not counted. Scalars
    (offsets, codec metadata) by equality; objects by type and attributes."""
    out = [] if out is None else out
    seen = set() if seen is None else seen
    key = (id(a), id(b))
    if key in seen:
        return out
    seen.add(key)
    if is_array(a) or is_array(b):
        if not (is_array(a) and is_array(b)):
            out.append({"path": path, "what": "array vs non-array"})
        elif str(a.dtype) != str(b.dtype) or tuple(a.shape) != tuple(b.shape):
            out.append({"path": path, "what": f"dtype / shape {a.dtype}{tuple(a.shape)} vs {b.dtype}{tuple(b.shape)}"})
        elif not eq(a, b):
            if used is not None and offset is not None and used(a, b, offset):
                out.append({"path": path, "what": "tail beyond the used rows", "tail_only": True})
            else:
                out.append({"path": path, "what": "tensor bytes"})
        return out
    if type(a) is not type(b):
        out.append({"path": path, "what": f"type {type(a).__name__} vs {type(b).__name__}"})
        return out
    if isinstance(a, (list, tuple)) and len(a) != len(b):
        out.append({"path": path, "what": f"length {len(a)} vs {len(b)}"})
        return out
    ca, cb = _children(a), _children(b)
    if not ca and not cb:
        if a != b:
            out.append({"path": path, "what": f"value {a!r} vs {b!r}"[:200]})
        return out
    da, db = dict(ca), dict(cb)
    if set(da) != set(db):
        out.append({"path": path, "what": f"attributes {sorted(map(str, set(da) ^ set(db)))[:6]}"})
    off = getattr(a, "offset", offset) if isinstance(getattr(a, "offset", None), int) else offset
    for k in sorted(set(da) & set(db), key=str):
        deep_diff(da[k], db[k], eq, used=used, path=f"{path}/{k}", out=out, seen=seen, offset=off)
    return out


BYTE_COMPARE = "byte views (uint8), bitwise"


def byte_equal(mx):
    """v0.2.5: tensors compared bitwise through byte views (`x.view(uint8)`): different NaN payloads or a signed zero
    differ, where `array_equal(..., equal_nan=True)` would call them equal."""
    def as_bytes(x):
        c = getattr(mx, "contiguous", None)
        x = c(x) if c is not None else x
        return x.view(mx.uint8)

    def eq(x, y):
        return bool(mx.array_equal(as_bytes(x), as_bytes(y)))

    def used(x, y, off):
        return x.ndim >= 3 and x.shape[2] >= off and eq(x[:, :, :off], y[:, :, :off])
    return eq, used


# ===================================================================================== pure: OLD-reference source proof
def source_digest(items: list) -> str:
    """The digest of a compared set: sha256 over the canonical [(name, NEW segment sha)] list, sorted by name."""
    return sha256_bytes(canon(sorted([[i.get("name"), i.get("new_sha256")] for i in items if isinstance(i, dict)])))


def _segments(src: str) -> dict:
    """{qualname: source segment} of every module-level function / class (and every method, `Class.method`) and every
    module-level assignment target (`NAME`) of a module's source."""
    import ast
    tree = ast.parse(src)
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out[node.name] = ast.get_source_segment(src, node, padded=False)
            if isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        out[f"{node.name}.{sub.name}"] = ast.get_source_segment(src, sub, padded=False)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        out.setdefault(n.id, ast.get_source_segment(src, node, padded=False))
    return out


def _resolve_chain(node, scope: dict):
    """The object an `ast.Name` / `ast.Attribute` chain names in `scope`, or None."""
    import ast
    if isinstance(node, ast.Name):
        return scope.get(node.id, None)
    if isinstance(node, ast.Attribute):
        base = _resolve_chain(node.value, scope)
        if base is None:
            return None
        try:
            return getattr(base, node.attr)
        except Exception:  # noqa: BLE001  a dynamic attribute: unresolved
            return None
    return None


def source_identity(fn, read_old, *, package: str = "mlx_vlm", old_pin: str | None = None) -> dict:
    """v0.2.5: the OLD reference's source identity. Starting from `fn` (the loaded NEW code's
    `_clone_prompt_cache_for_apc`), walk everything it reaches inside `package` -- module-level functions and classes named
    by its body (names, attribute chains through modules, imports inside the function), whole classes (methods, bases),
    and module-level constants it reads -- and compare each one's AST source segment with the same qualname's segment in
    the OLD pin's file (`read_old(relpath) -> source text or None`: `git show <OLD pin>:<relpath>` from the submodule's
    object store). Records the compared set, each side's segment sha, the digest of the set and `identical`."""
    import ast
    import importlib
    import inspect
    import types
    pkg = importlib.import_module(package)
    root = Path(pkg.__file__).resolve().parent.parent

    def mod_of(obj):
        m = getattr(obj, "__module__", None) if not isinstance(obj, types.ModuleType) else obj.__name__
        return m if isinstance(m, str) and (m == package or m.startswith(package + ".")) else None

    new_src_cache, old_seg_cache, old_text_cache = {}, {}, {}

    def old_text(rel):
        if rel not in old_text_cache:
            t = read_old(rel)
            old_text_cache[rel] = t if isinstance(t, str) else None
        return old_text_cache[rel]

    def old_module_text(modname):
        """The OLD pin's source of a package module (`a/b.py` or `a/b/__init__.py`), None when absent."""
        base = modname.replace(".", "/")
        t = old_text(base + ".py")
        return t if t is not None else old_text(base + "/__init__.py")

    def bindings(modname, src):
        """v0.2.6: {name: what binds it} at module level -- a definition / assignment, `from X import Y` (X resolved),
        `import X` -- so the two pins' bindings of the names an item reads can be compared."""
        out = {}
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return None
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out[node.name] = ("def", node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                # v0.2.7 (Sol 1): an assignment binds by its VALUE (the statement's source), so `helper = a` and
                # `helper = b` are different bindings at the two pins
                seg = ast.get_source_segment(src, node, padded=False) or ast.dump(node)
                for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                    for n in ast.walk(t):
                        if isinstance(n, ast.Name):
                            out[n.id] = ("assign", n.id, sha256_bytes(seg.encode()))
            elif isinstance(node, ast.ImportFrom):
                b = resolve_base(modname, node)
                for al in node.names:
                    out[al.asname or al.name] = ("from", b, al.name)
            elif isinstance(node, ast.Import):
                for al in node.names:
                    out[al.asname or al.name.split(".")[0]] = ("import", al.name if al.asname else al.name.split(".")[0])
        return out

    def in_pkg(modname):
        return isinstance(modname, str) and (modname == package or modname.startswith(package + "."))

    def new_module_text(modname):
        try:
            return new_segments(modname)[1]
        except Exception:  # noqa: BLE001  not a module with source (or not importable): no binding to compare
            return None

    def reexport_diff(base, attr, depth=0, seen_=None):
        """v0.2.7 (Sol 1): how `base` binds `attr` at the NEW and the OLD pin, followed through re-exports (`from X
        import attr` inside the package) to the defining module. None when equal along the whole chain, else the first
        differing link `base.attr`."""
        seen_ = set() if seen_ is None else seen_
        if not in_pkg(base) or (base, attr) in seen_ or depth > 16:
            return None
        seen_.add((base, attr))
        nt, ot = new_module_text(base), old_module_text(base)
        if nt is None and ot is None:
            return None
        nb_ = bindings(base, nt) if nt is not None else None
        ob_ = bindings(base, ot) if ot is not None else None
        nbv, obv = (nb_ or {}).get(attr), (ob_ or {}).get(attr)
        if nbv is None and obv is None:
            # a submodule reached as an attribute of its package (`pkg.sub`): no binding in the package's source
            return None
        if nbv != obv:
            return f"{base}.{attr}"
        if nbv[0] == "from":
            return reexport_diff(nbv[1], nbv[2], depth + 1, seen_)
        return None

    def old_target_exists(base, attr):
        """At the OLD pin: `from base import attr` resolves (a module-level binding of base, or a submodule)."""
        if not (base == package or base.startswith(package + ".")):
            return True                 # outside the package: not walked (the pinned environment's)
        t = old_module_text(base)
        if t is None:
            return False
        b = bindings(base, t)
        return bool(b and attr in b) or old_module_text(f"{base}.{attr}") is not None

    def new_segments(modname):
        if modname not in new_src_cache:
            m = sys.modules.get(modname) or importlib.import_module(modname)
            path = Path(inspect.getsourcefile(m)).resolve()
            src = path.read_text()
            new_src_cache[modname] = (str(path.relative_to(root)), src, _segments(src), m)
        return new_src_cache[modname]

    def old_segments(rel):
        if rel not in old_seg_cache:
            text = old_text(rel)
            try:
                old_seg_cache[rel] = _segments(text) if isinstance(text, str) else None
            except SyntaxError:         # an unparsable OLD file: nothing in it is identical (every item differs)
                old_seg_cache[rel] = None
        return old_seg_cache[rel]

    def module_imports(modname, src):
        """{bound name: (module, attr)} of a module's top-level `from X import Y` (constants it reads come from there)."""
        out = {}
        for node in ast.parse(src).body:
            if isinstance(node, ast.ImportFrom):
                base = resolve_base(modname, node)
                for al in node.names:
                    out[al.asname or al.name] = (base, al.name)
        return out

    def resolve_base(modname, node):
        base = node.module or ""
        if node.level:
            parts = modname.split(".")
            m = sys.modules.get(modname)
            pkgname = ".".join(parts[: len(parts) - node.level + (1 if hasattr(m, "__path__") else 0)])
            base = f"{pkgname}.{base}" if base else pkgname
        return base

    def push_constant(base, name):
        """A module-level constant of another module of the package, imported by name (`from ..x import CONST`)."""
        if not (base == package or base.startswith(package + ".")):
            return
        try:
            segs_b = new_segments(base)[2]
        except Exception:  # noqa: BLE001  not a module with source
            return
        if name in segs_b and (base, name) not in seen:
            seen.add((base, name))
            todo.append((base, name))

    todo, seen, items, unresolved = [], set(), [], set()

    def push(obj):
        """A function -> its top-level definition (a method -> its whole class); a class -> its top-level class."""
        obj = inspect.unwrap(obj) if callable(obj) else obj
        modname = mod_of(obj)
        if modname is None or isinstance(obj, types.ModuleType):
            return
        qual = getattr(obj, "__qualname__", None)
        if not isinstance(qual, str) or "<locals>" in qual:
            return
        key = (modname, qual.split(".")[0])
        if key not in seen:
            seen.add(key)
            todo.append(key)

    push(fn)
    while todo:
        modname, qual = todo.pop()
        rel, src, segs, mod = new_segments(modname)
        seg = segs.get(qual)
        if seg is None:
            unresolved.add(f"{modname}:{qual}")
            continue
        olds = old_segments(rel)
        oseg = None if olds is None else olds.get(qual)
        item = {"name": f"{modname}:{qual}", "path": rel, "new_sha256": sha256_bytes(seg.encode()),
                "old_sha256": None if oseg is None else sha256_bytes(oseg.encode())}
        items.append(item)
        scope = dict(vars(mod))
        origin = module_imports(modname, src)
        tree = ast.parse(seg)
        # v0.2.6: the names the item reads resolve at BOTH pins -- its module's bindings of them (definition, import
        # source) equal at the OLD pin, every OLD import of the package reachable there (else unresolved)
        read = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        nb, ob = bindings(modname, src) or {}, (bindings(modname, old_text(rel)) if old_text(rel) else None)
        if oseg is not None and ob is not None:
            diff = sorted(n for n in read if n != qual and (n in nb or n in ob) and nb.get(n) != ob.get(n))
            # v0.2.7 (Sol 1): a name read through an import is followed through the re-exports of the package at both
            # pins (`from .c import helper`, c re-exporting another function), and an attribute chain through a package
            # module (`c.helper`) compares that module's binding of the attribute at both pins
            for n in sorted(read):
                b = nb.get(n)
                if n not in diff and b is not None and b == ob.get(n) and b[0] == "from":
                    d = reexport_diff(b[1], b[2])
                    if d:
                        diff.append(f"{n} (re-export {d})")
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                    base_obj = _resolve_chain(node.value, scope)
                    if isinstance(base_obj, types.ModuleType) and in_pkg(base_obj.__name__):
                        d = reexport_diff(base_obj.__name__, node.attr)
                        label = f"{base_obj.__name__}.{node.attr}"
                        if d and not any(label in x for x in diff):
                            diff.append(f"{label} (binding {d})")
            if diff:
                item["binding_differs"] = sorted(diff)
            for n in sorted(read):
                b = ob.get(n)
                if b and b[0] == "from" and not old_target_exists(b[1], b[2]):
                    unresolved.add(f"{modname}:{qual}: the OLD pin binds {n} from {b[1]} import {b[2]}, absent there")
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    base = resolve_base(modname, node)
                    for al in node.names:
                        if not old_target_exists(base, al.name):
                            unresolved.add(f"{modname}:{qual}: from {base} import {al.name} is absent at the OLD pin")
        for node in ast.walk(tree):     # imports inside the function / class bind into its scope
            if isinstance(node, ast.ImportFrom):
                base = resolve_base(modname, node)
                for al in node.names:
                    origin[al.asname or al.name] = (base, al.name)
                    try:
                        m = importlib.import_module(base)
                        scope[al.asname or al.name] = getattr(m, al.name) if hasattr(m, al.name) else \
                            importlib.import_module(f"{base}.{al.name}")
                    except Exception:  # noqa: BLE001
                        unresolved.add(f"{modname}:{qual}: from {base} import {al.name}")
            elif isinstance(node, ast.Import):
                for al in node.names:
                    try:
                        m = importlib.import_module(al.name)
                        scope[al.asname or al.name.split(".")[0]] = m if al.asname else \
                            importlib.import_module(al.name.split(".")[0])
                    except Exception:  # noqa: BLE001
                        unresolved.add(f"{modname}:{qual}: import {al.name}")
        for node in ast.walk(tree):
            if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(getattr(node, "ctx", None), ast.Load):
                obj = _resolve_chain(node, scope)
                if obj is None:
                    continue
                if isinstance(obj, (types.FunctionType, type)):
                    push(obj)
                elif isinstance(node, ast.Name) and node.id in origin and not isinstance(obj, types.ModuleType) \
                        and not callable(obj):
                    push_constant(*origin[node.id])     # a constant imported from another module of the package
                elif isinstance(node, ast.Name) and node.id in segs and node.id != qual \
                        and not isinstance(obj, types.ModuleType) and mod_of(obj) is None and not callable(obj):
                    key = (modname, node.id)        # a module-level constant of this module
                    if key not in seen:
                        seen.add(key)
                        todo.append(key)
    items.sort(key=lambda i: i["name"])
    differ = [i["name"] for i in items if i["old_sha256"] != i["new_sha256"] or i.get("binding_differs")]
    return {"old_pin": old_pin, "package": package, "start": f"{getattr(fn, '__module__', None)}:"
            f"{getattr(fn, '__qualname__', None)}", "compared": [i["name"] for i in items], "items": items,
            "differ": differ, "unresolved": sorted(unresolved), "digest": source_digest(items),
            "identical": bool(items) and not differ and not unresolved,
            "method": "AST source segments (module-level defs / classes / constants) reached from the start, NEW loaded "
                      "code vs `git show <OLD pin>:<path>`; v0.2.6: the names each item reads bound alike at both "
                      "pins (definition / import source), OLD imports of the package reachable at the OLD pin, an "
                      "unresolved dependency never identical"}


class PinObjectMissing(Refused):
    """Fix 8b: a fork pin whose commit is absent from the submodule's object store (a setup error, never a pass)."""


def _repo_label(repo: Path) -> str:
    """The store as a stack-relative path (never an absolute home path)."""
    root = Path(__file__).resolve().parents[2]
    try:
        return str(Path(repo).resolve().relative_to(root))
    except ValueError:
        return Path(repo).name


def pin_object_problem(repo: Path, rev: str) -> str | None:
    """None when `rev` names a commit in `repo`'s object store (`git cat-file -e <rev>^{commit}`, read-only), else the
    refusal: the pin, the store, and how to obtain it (fetch it from the sibling fork `../mlx-vlm` beside the stack)."""
    import subprocess
    r = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{rev}^{{commit}}"], capture_output=True, text=True)
    if r.returncode == 0:
        return None
    label = _repo_label(repo)
    return (f"the fork pin {rev} is not in the object store of {label} (a setup error, never a pass): obtain it by "
            f"fetching it from the sibling fork, from the stack root `git -C {label} fetch ../../../mlx-vlm {rev}` "
            f"(the fork `../mlx-vlm` beside the stack, or its published remote), then rerun")


def git_show_reader(repo: Path, rev: str):
    """`read_old` for `source_identity`: `git -C <repo> show <rev>:<relpath>` (read-only; None when the path is absent at
    the pin). Fix 8b: a pin whose commit is not in the store raises `PinObjectMissing` naming it, the store and the fetch."""
    import subprocess
    problem = pin_object_problem(repo, rev)
    if problem:
        raise PinObjectMissing(problem)

    def read(rel):
        r = subprocess.run(["git", "-C", str(repo), "show", f"{rev}:{rel}"], capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None
    return read


# =========================================================================================== pure: verdict functions
def calibration_verdict(cal) -> dict:
    """The allocator calibration from its raw readings (A2a + the edge-invisible spike)."""
    if not isinstance(cal, dict) or not isinstance(cal.get("readings"), dict) or not isinstance(cal.get("spike"), dict):
        return {"verdict": "FAIL", "fail": ["no calibration readings"]}
    r, s = cal["readings"], cal["spike"]
    need = ("a0", "c0", "p_reset", "a1", "p1", "p_reset2", "a2", "c2", "c3")
    if any(not isinstance(r.get(k), int) for k in need):
        return {"verdict": "FAIL", "fail": [f"readings incomplete: {sorted(k for k in need if not isinstance(r.get(k), int))}"]}
    known = cal.get("known_bytes", KNOWN)
    spike = cal.get("spike_bytes", SPIKE)
    tol = cal.get("tolerance_bytes", TOL)
    fail = []
    if r["p_reset"] != 0 or r["p_reset2"] != 0:
        fail.append(f"A2a: a reset peak reads {r['p_reset']} / {r['p_reset2']} (need 0)")
    if abs(r["a1"] - r["a0"] - known) > tol:
        fail.append(f"known allocation moved active by {r['a1'] - r['a0']} (need {known} +- {tol})")
    if abs(r["p1"] - r["a1"]) > tol:
        fail.append(f"A2a: the peak after reset + allocation reads {r['p1']}, active is {r['a1']} (need the absolute active)")
    if abs(r["a2"] - r["a0"]) > tol:
        fail.append(f"free: active {r['a2']} did not return to {r['a0']}")
    if r["c2"] < r["c0"] + known - tol:
        fail.append(f"free: allocator cache {r['c2']} did not take the freed {known}")
    if r["c3"] > r["c0"] + tol:
        fail.append(f"clear: allocator cache {r['c3']} did not empty to {r['c0']}")
    w = s.get("window") or {}
    keys = ("start_active", "start_cache", "end_active", "end_cache", "peak", "resident_bound", "cache_limit")
    if any(not isinstance(w.get(k), int) for k in keys) or w.get("fence_failed"):
        fail.append("spike window unreadable (a field missing, `cache_limit` included, or a failed fence)")
    else:
        st, en = w["start_active"] + w["start_cache"], w["end_active"] + w["end_cache"]
        if abs(en - st) > tol:
            fail.append(f"the spike is visible at an edge (start total {st}, end total {en}): not an edge-invisible spike")
        if w["peak"] < w["start_active"] + spike - tol:
            fail.append(f"window peak {w['peak']} missed the spike (start active {w['start_active']} + {spike})")
        # v0.2.5: the readout must carry the cache allowance AND the spike (a bound dominated by the cache limit alone
        # passes `st + spike - tol` whether or not the peak term caught the spike)
        need_rb = st + w["cache_limit"] + spike - tol
        if w["resident_bound"] < need_rb:
            fail.append(f"the threshold readout (resident_bound {w['resident_bound']}) < start total {st} + cache limit "
                        f"{w['cache_limit']} + spike {spike} - tol: it missed the edge-invisible spike, I3's gate would "
                        f"be void")
    return {"verdict": "FAIL" if fail else "PASS", "fail": fail}


def known_positive_verdict(kp) -> dict:
    """Today's whole-cache restore must exceed the expansion peak bound by more than half its summed source layers.
    v0.2.5: it counts only from ONE completed, fenced restore window (kind `restore`, outcome `done`, `fence_failed`
    false) with the source released inside it (`source_released` true); otherwise it is a measurement failure --
    `inconclusive` (the cell's trials are not judged), never a void or a pass."""
    kp = kp if isinstance(kp, dict) else {}
    w = kp.get("window") if isinstance(kp.get("window"), dict) else {}
    src = kp.get("source_layers")
    inc = []
    if not w:
        inc.append("no single restore window")
    else:
        if w.get("kind") != "restore":
            inc.append(f"window kind {w.get('kind')!r} (need restore)")
        if w.get("outcome") != "done":
            inc.append(f"window outcome {w.get('outcome')!r} ({w.get('reason')}), not a completed restore")
        if w.get("fence_failed") is not False:
            inc.append(f"fence_failed {w.get('fence_failed')!r} (the readout is unusable)")
    if kp.get("source_released") is not True:
        inc.append(f"source_released {kp.get('source_released')!r} (no evidence the source was released inside the window)")
    if not isinstance(src, list) or not src or any(not isinstance(w.get(k), int) for k in ("peak", "end_active")):
        inc.append("known positive unreadable (window / source layer sizes)")
    if inc:
        return {"void": False, "inconclusive": True, "reason": "; ".join(inc)}
    bound = w["end_active"] + max(src) + M
    excess = w["peak"] - bound
    need = sum(src) / 2
    return {"void": not excess > need, "inconclusive": False, "bound": bound, "excess": excess, "need": need,
            "reason": None if excess > need else f"peak exceeds the expansion bound by {excess} <= half the source {need}"}


def trial_checks(kind: str, t: dict) -> dict:
    """Spec criterion 2 bounds on one served conversion window (bytes from the instrument's own layer sizes).
    v0.2.5: a failed fence is a measurement failure -- INCONCLUSIVE, and nothing derived from that window (its outcome,
    the bounds, the post-clear drop) is judged; the would-be findings are recorded under `unjudged`."""
    w = t.get("window") or {}
    src, dst = t.get("source_layers"), t.get("dest_layers")
    fail, inc = [], []
    if isinstance(w, dict) and w.get("fence_failed"):
        unjudged = []
        if "dest_layers" in t and dst is None:
            unjudged.append(f"returned nothing (returned={t.get('returned')!r})")
        if w.get("outcome") != "done":
            unjudged.append(f"outcome {w.get('outcome')!r} ({w.get('reason')})")
        return {"verdict": "INCONCLUSIVE", "fail": [], "bounds": {}, "margins": {}, "unjudged": unjudged,
                "inconclusive": ["the window's fence failed (a measurement failure: readout unusable, not judged)"]}
    if "dest_layers" in t and dst is None:
        # the conversion ran and returned nothing (no destination): a candidate FAIL, never an unreadable record
        fail.append(f"the conversion returned nothing (no destination; returned={t.get('returned')!r}, outcome "
                    f"{w.get('outcome')!r}, {w.get('reason')})")
        return {"verdict": "FAIL", "fail": fail, "inconclusive": [], "bounds": {}, "margins": {}}
    need = ("start_active", "end_active", "peak")
    if any(not isinstance(w.get(k), int) for k in need) or not isinstance(src, list) or not isinstance(dst, list) \
            or not src or len(src) != len(dst):
        return {"verdict": "INCONCLUSIVE", "fail": [], "inconclusive": ["window / layer sizes unreadable"]}
    if w.get("kind") != KIND_WINDOW[kind]:
        fail.append(f"window kind {w.get('kind')!r} (need {KIND_WINDOW[kind]})")
    if w.get("outcome") != "done":
        fail.append(f"conversion outcome {w.get('outcome')!r} ({w.get('reason')})")
    sa, ea, pk = w["start_active"], w["end_active"], w["peak"]
    bounds = {}
    if kind == "expand_parked":
        delta = sum(dst) - sum(src)
        bounds = {"peak_max": ea + max(src) + M, "growth_max": delta + M}
        if pk > bounds["peak_max"]:
            fail.append(f"peak {pk} > end active + largest released + M = {bounds['peak_max']}")
        if ea - sa > bounds["growth_max"]:
            fail.append(f"end - start {ea - sa} > sum(floor - compact) + M = {bounds['growth_max']}")
    elif kind == "compact_release":
        delta = sum(src) - sum(dst)
        bounds = {"peak_max": sa + max(dst) + M, "drop_min": delta - M}
        if pk > bounds["peak_max"]:
            fail.append(f"peak {pk} > start active + largest allocated + M = {bounds['peak_max']}")
        if sa - ea < bounds["drop_min"]:
            fail.append(f"start - end {sa - ea} < sum(floor - compact) - M = {bounds['drop_min']}")
    else:   # keeps its source: expand_interior, compact_keep
        bounds = {"peak_max": ea + max(dst) + M, "growth_max": sum(dst) + M}
        if pk > bounds["peak_max"]:
            fail.append(f"peak {pk} > end active + largest allocated + M = {bounds['peak_max']}")
        if ea - sa > bounds["growth_max"]:
            fail.append(f"end - start {ea - sa} > destination bytes + M = {bounds['growth_max']}")
    pc = t.get("post_clear_active")
    if not isinstance(pc, int):
        inc.append("no post-clear active reading")
    elif ea - pc > M:
        fail.append(f"after the window and mx.clear_cache() active fell by {ea - pc} > M (a leaked source)")
    own, want = t.get("ownership"), EXPECTED_OWNERSHIP[kind]
    if not isinstance(own, dict):
        inc.append("no ownership record")
    else:
        bad = {k: own.get(k) for k, v in want.items() if own.get(k) is not v}
        if bad:
            fail.append(f"ownership {bad} (expected {want})")
    if t.get("path") != KIND_PATH[kind]:
        fail.append(f"exercised through {t.get('path')!r}, not the pool's served path {KIND_PATH[kind]!r}")
    margins = {k: (v - pk if k == "peak_max" else v - (ea - sa) if k == "growth_max" else (sa - ea) - v)
               for k, v in bounds.items()}
    return {"verdict": "FAIL" if fail else "INCONCLUSIVE" if inc else "PASS", "fail": fail, "inconclusive": inc,
            "bounds": bounds, "margins": margins}


def old_reference_problems(ref) -> list:
    """v0.2.5: the run's proof that the OLD reference (`_clone_prompt_cache_for_apc` and every function / class it reaches
    inside mlx_vlm) is source-identical to the OLD pin: every compared item's NEW and OLD segment shas equal, none missing,
    the recorded digest recomputing over the compared set. Empty: proven."""
    if not isinstance(ref, dict):
        return ["no OLD-reference source-identity proof recorded"]
    items = ref.get("items")
    if not isinstance(items, list) or not items:
        return ["the OLD-reference proof compares nothing"]
    p = []
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("new_sha256"), str) or it.get("old_sha256") != it["new_sha256"]:
            p.append(f"{(it or {}).get('name')!r}: source differs from (or is missing at) the OLD pin")
        elif it.get("binding_differs"):
            p.append(f"{it.get('name')!r}: the OLD pin binds {it['binding_differs'][:4]} otherwise (v0.2.6)")
    unres = ref.get("unresolved")
    if not isinstance(unres, list) or unres:
        # v0.2.6: an unresolved dependency refuses (records before it carry the list; a missing one is not a proof)
        p.append(f"unresolved dependencies in the OLD-reference walk: {unres if isinstance(unres, list) else 'unrecorded'}"
                 [:300])
    if ref.get("digest") != source_digest(items):
        p.append("the OLD-reference digest does not recompute over its compared set")
    if ref.get("identical") is not True:
        p.append("the proof does not record identity")
    return p


def generator_problems(ident: dict) -> list:
    """v0.2.5: both continuations ran the same shipped generator (recorded per leg: function, source sha, draft kind)."""
    g = ident.get("generator") if isinstance(ident.get("generator"), dict) else None
    if g is None or not all(isinstance(g.get(k), dict) for k in ("old", "new")):
        return ["no per-leg generator record"]
    o, n = g["old"], g["new"]
    if not o.get("function") or not o.get("source_sha256") or o != n:
        return [f"the legs ran different (or unrecorded) generators: {o} vs {n}"]
    if o.get("draft_kind") != "mtp":
        return [f"draft kind {o.get('draft_kind')!r} (need MTP engaged on both legs)"]
    # v0.2.6: per-leg MTP counters (drafted / accepted), recorded where the generator exposes them (the drafter's
    # speculative_total_* counters); a leg with zero accepted drafts (or no speculative round) is INCONCLUSIVE
    m = ident.get("mtp")
    if isinstance(m, dict):
        p = []
        for leg in ("old", "new"):
            c = m.get(leg)
            if c == "unavailable" or c is None:
                continue                    # the generator exposes no counters: recorded, not judged
            acc = c.get("accepted") if isinstance(c, dict) else None
            if not (isinstance(acc, int) and acc > 0):
                p.append(f"the {leg} leg accepted {acc!r} MTP drafts (drafted {(c or {}).get('drafted')!r}): MTP not "
                         f"shown engaged")
        return p
    return []


def tensor_verdict(ident: dict) -> dict:
    """v0.2.7: 3(b)'s tensor identity on its own -- the used packed KV, recurrent state, metadata, offsets and floor
    compared bitwise (`BYTE_COMPARE`); a counted structural / tensor difference FAILs, another comparison method is
    INCONCLUSIVE (it does not establish bitwise identity)."""
    counted = [d for d in ident.get("structure") or [] if not d.get("tail_only")]
    tail = len(ident.get("structure") or []) - len(counted)
    if counted:
        return {"verdict": "FAIL", "fail": [f"{len(counted)} structural / tensor difference(s), first {counted[0]}"],
                "tail_only": tail}
    if ident.get("compare") != BYTE_COMPARE:
        return {"verdict": "INCONCLUSIVE", "fail": [], "tail_only": tail,
                "reason": f"tensors compared by {ident.get('compare')!r}, not {BYTE_COMPARE!r}"}
    return {"verdict": "PASS", "fail": [], "tail_only": tail}


def continuation_verdict(ident: dict, *, completed: bool = True) -> dict:
    """v0.2.7: 3(b)'s continuation token ids (graded only after MTP engagement is shown on both legs)."""
    ids = ident.get("ids") if isinstance(ident.get("ids"), dict) else {}
    if not (isinstance(ids.get("old"), list) and isinstance(ids.get("new"), list)) or not ids["old"]:
        if completed:
            return {"verdict": "FAIL", "fail": ["continuation token ids missing on a completed run"]}
        return {"verdict": "INCONCLUSIVE", "fail": [], "reason": "continuation ids missing (the run did not complete)"}
    if ids["old"] != ids["new"]:
        i = next((k for k, (p, q) in enumerate(zip(ids["old"], ids["new"])) if p != q), min(len(ids["old"]), len(ids["new"])))
        return {"verdict": "FAIL", "fail": [f"continuation token ids differ (first divergence {i})"]}
    return {"verdict": "PASS", "fail": []}


def identity_verdict(ident, *, completed: bool = True, old_reference=None, require_reference: bool = False) -> dict:
    """3(b). INCONCLUSIVE only for an instrument fault before the comparison (nothing recorded, or the run did not complete
    before the continuations); a counted structural difference is a FAIL whatever the ids; on a completed run, missing
    continuation ids (incl. a NEW expansion that returned nothing) are a FAIL. v0.2.5 (`require_reference`): without the
    OLD-reference source-identity proof, a bitwise (byte-view) comparison, or a shared generator record on both legs, the
    comparison does not establish OLD/NEW identity -- INCONCLUSIVE (a FAIL still stands)."""
    if not isinstance(ident, dict) or not isinstance(ident.get("structure"), list) or not isinstance(ident.get("ids"), dict):
        return {"verdict": "INCONCLUSIVE", "reason": "3(b) not recorded", "fail": []}
    if require_reference:
        # v0.2.6: the proof is checked BEFORE 3(b) is graded -- without it nothing is graded (not even a structural
        # difference: the reference itself is unproven)
        ref_bad = old_reference_problems(old_reference)
        if ref_bad:
            return {"verdict": "INCONCLUSIVE", "fail": [], "reason": "3(b) not graded: the OLD-reference source-identity "
                    "proof does not hold (" + "; ".join(ref_bad[:4]) + ")"}
        # v0.2.7 (Sol 1): tensor identity is graded on its own; MTP engagement (accepted drafts > 0 on both legs, and
        # the shared shipped generator) is checked BEFORE the continuation ids are graded -- a leg that did not show
        # MTP engaged leaves the continuation ungraded (INCONCLUSIVE), whatever its ids
        tensors = tensor_verdict(ident)
        gen_bad = generator_problems(ident)
        if gen_bad:
            cont = {"verdict": "INCONCLUSIVE", "fail": [], "graded": False,
                    "reason": "continuation ids not graded: " + "; ".join(gen_bad)}
        else:
            cont = dict(continuation_verdict(ident, completed=completed), graded=True)
        parts = {"tensors": tensors, "continuation": cont}
        fail = [x for p in parts.values() for x in p["fail"]]
        reasons = [p["reason"] for p in parts.values() if p["verdict"] == "INCONCLUSIVE" and p.get("reason")]
        verdict = "FAIL" if fail else "INCONCLUSIVE" if reasons else "PASS"
        out = {"verdict": verdict, "fail": fail, "tensors": tensors, "continuation": cont,
               "tail_only": tensors.get("tail_only", 0)}
        if reasons:
            out["reason"] = "; ".join(reasons)
        return out
    counted = [d for d in ident["structure"] if not d.get("tail_only")]
    ids = ident["ids"]
    fail = []
    if counted:
        fail.append(f"{len(counted)} structural / tensor difference(s), first {counted[0]}")
    if not (isinstance(ids.get("old"), list) and isinstance(ids.get("new"), list)) or not ids["old"]:
        if fail:
            return {"verdict": "FAIL", "fail": fail + ["continuation ids missing"],
                    "tail_only": len(ident["structure"]) - len(counted)}
        if completed:
            return {"verdict": "FAIL", "fail": ["continuation token ids missing on a completed run"],
                    "tail_only": len(ident["structure"]) - len(counted)}
        return {"verdict": "INCONCLUSIVE", "reason": "continuation ids missing (the run did not complete)", "fail": fail}
    if ids["old"] != ids["new"]:
        i = next((k for k, (p, q) in enumerate(zip(ids["old"], ids["new"])) if p != q), min(len(ids["old"]), len(ids["new"])))
        fail.append(f"continuation token ids differ (first divergence {i})")
    return {"verdict": "FAIL" if fail else "PASS", "fail": fail, "tail_only": len(ident["structure"]) - len(counted)}


def planned_cells() -> list:
    return [(lay, b) for lay in LAYOUTS for b in BOUNDARIES]


def analyze(run: dict) -> dict:
    out = {"calibration": calibration_verdict(run.get("calibration")), "cells": {}, "inconclusive": [], "fail": []}
    if out["calibration"]["verdict"] != "PASS":
        out["verdict"] = "VOID"
        out["void"] = ["allocator calibration: " + "; ".join(out["calibration"]["fail"])]
        return out
    void = []
    cells = {(c.get("layout"), c.get("boundary_id")): c for c in run.get("cells") or []}
    for key in planned_cells():
        c = cells.get(key)
        name = f"{key[0]}/{key[1]}"
        if c is None:
            out["inconclusive"].append(f"{name}: cell not run")
            continue
        kp = known_positive_verdict(c.get("known_positive"))
        res = {"known_positive": kp, "trials": {}}
        if kp.get("inconclusive"):
            # v0.2.5: a known positive that is not a completed, fenced, source-released restore is a measurement failure;
            # the cell's trials are not judged against an unvalidated instrument
            out["inconclusive"].append(f"{name}: known positive not usable ({kp['reason']}): the cell's trials not judged")
            out["cells"][name] = res
            continue
        if kp["void"]:
            void.append(f"{name}: known positive void ({kp['reason']})")
            out["cells"][name] = res
            continue
        for kind in KINDS:
            t = (c.get("trials") or {}).get(kind)
            if t is None:
                out["inconclusive"].append(f"{name}: {kind} not run")
                continue
            r = trial_checks(kind, t)
            res["trials"][kind] = r
            out["fail"] += [f"{name} {kind}: {x}" for x in r["fail"]]
            out["inconclusive"] += [f"{name} {kind}: {x}" for x in r["inconclusive"]]
        out["cells"][name] = res
    out["identity_3b"] = identity_verdict(run.get("identity_3b"), completed=run.get("status") == "complete",
                                          old_reference=run.get("old_reference"), require_reference=True)
    if out["identity_3b"]["verdict"] == "FAIL":
        out["fail"] += [f"3(b): {x}" for x in out["identity_3b"]["fail"]]
    elif out["identity_3b"]["verdict"] == "INCONCLUSIVE":
        out["inconclusive"].append(f"3(b): {out['identity_3b'].get('reason')}")
    if run.get("status") != "complete":
        out["inconclusive"].append(f"run status {run.get('status')!r}")
    out["void"] = void
    out["verdict"] = "VOID" if void else "FAIL" if out["fail"] else "INCONCLUSIVE" if out["inconclusive"] else "PASS"
    return out


# ================================================================================================= fixtures (freeze)
def sized_prompt(tok, ids_all: list, seed: int, target: int) -> tuple[list, int]:
    """C1's construction (`m86_w4_c1_drift.fixture_prompt`, generalised to a target): a seeded corpus slice in the
    `Here is some code` wrapper, chat template with thinking on, one correction step on the slice length."""
    rng = random.Random(f"{seed}-{target}")
    L = target - 64
    if len(ids_all) < L + 400:
        raise Refused(f"corpus holds {len(ids_all)} tokens, a {target} prompt needs {L + 400}")
    off = rng.randint(0, len(ids_all) - L - 200)

    def build(n):
        code = tok.decode(ids_all[off: off + n])
        msgs = [{"role": "user", "content": "Here is some code:\n\n" + code + "\n\nExplain what this code does and identify "
                                            "any bugs."}]
        return list(tok.encode(tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False,
                                                       enable_thinking=True)))
    pids = build(L)
    pids = build(L + (target - len(pids)))
    return pids, off


def fixtures_problems(doc: dict, proof_sha: str | None = None) -> list:
    p = []
    if doc.get("schema") != SCHEMA_FIXTURES:
        return [f"schema {doc.get('schema')!r}"]
    if proof_sha is not None and (doc.get("bindings") or {}).get("proof_sha256") != proof_sha:
        p.append("fixtures bound to another proof")
    if doc.get("margin_bytes") != M:
        p.append(f"margin {doc.get('margin_bytes')!r} != {M}")
    cells = {c.get("boundary_id"): c for c in doc.get("prompts") or []}
    if sorted(cells) != sorted(BOUNDARIES):
        p.append(f"prompts for {sorted(cells)} (need {sorted(BOUNDARIES)})")
    for bid, c in cells.items():
        pids = c.get("prompt_ids")
        if not isinstance(pids, list) or sha256_bytes(canon(pids)) != c.get("prompt_sha256"):
            p.append(f"{bid}: prompt ids missing or not hashing to prompt_sha256")
        elif abs(len(pids) - BOUNDARIES.get(bid, 0)) > 2048 or len(pids) + CONT_TOKENS > CAP:
            p.append(f"{bid}: {len(pids)} tokens is not ~{BOUNDARIES.get(bid)} under the cap")
    return p


def proof_fork_pin(proof: dict) -> str | None:
    return (((proof.get("gitlinks") or {}).get("new") or {}).get("src/mlx-vlm"))


def cmd_freeze(a, tokenizer=None, corpus_fn=None, fork_sha_fn=None) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        proof, proof_sha = load_json_sha(a.proof)
        pin = proof_fork_pin(proof)
        fork_sha = (fork_sha_fn or _fork_sha)()
        if not pin or fork_sha != pin:
            raise Refused(f"mlx_vlm resolves to a fork at {str(fork_sha)[:12]}, the proof pins the new src/mlx-vlm "
                          f"{str(pin)[:12]} (PYTHONPATH=<the m87/s1 fork>)")
        if tokenizer is None:
            from bench.s34_carry_over import load_tokenizer
            tokenizer = load_tokenizer(TOKENIZER)
        if corpus_fn is None:
            import m86_w2_teacher_forced as w2
            corpus_fn = w2.corpus
        ids_all, corpus_meta = corpus_fn(tokenizer)
        ids_all = list(ids_all)
        prompts = []
        for bid, target in BOUNDARIES.items():
            pids, off = sized_prompt(tokenizer, ids_all, SEED, target)
            prompts.append({"boundary_id": bid, "target": target, "seed": SEED, "offset": off, "prompt_ids": pids,
                            "prompt_sha256": sha256_bytes(canon(pids)), "boundary": len(pids) - 1})
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    doc = {"schema": SCHEMA_FIXTURES, "created": now(), "bindings": {"proof_sha256": proof_sha, "fork_sha": fork_sha},
           "margin_bytes": M, "cap": CAP, "boundaries": BOUNDARIES, "layouts": list(LAYOUTS), "kinds": list(KINDS),
           "continuation": {"tokens": CONT_TOKENS, "seed": CONT_SEED, "cell": list(ID_CELL)},
           "calibration": {"known_bytes": KNOWN, "spike_bytes": SPIKE, "tolerance_bytes": TOL},
           "corpus": corpus_meta, "script_sha256": SCRIPT_SHA256, "prompts": prompts}
    bad = fixtures_problems(doc, proof_sha)
    if bad:
        print(f"REFUSED: built fixtures invalid: {bad[:5]}", file=sys.stderr)
        return EXIT_REFUSED
    write_new(out, doc)
    print(json.dumps({"out": str(out), "tokens": {p["boundary_id"]: len(p["prompt_ids"]) for p in prompts}}))
    return EXIT_PASS


def _fork_sha() -> str:
    import mlx_vlm
    import m86_w2_teacher_forced as w2
    return w2.git_sha(Path(mlx_vlm.__file__).resolve().parents[1])


# ======================================================================================================= GPU: run
def calibrate() -> dict:
    """Before any weights load: the known-value sequence and the edge-invisible spike through the candidate's readout."""
    import mlx.core as mx
    from mlx_vlm import apc_serial as S
    mx.set_cache_limit(CACHE_LIMIT)
    gc.collect()
    mx.clear_cache()
    S.sync_streams()

    def act():
        S.sync_streams()
        return int(mx.get_active_memory())

    r = {"a0": act(), "c0": int(mx.get_cache_memory())}
    mx.reset_peak_memory()
    r["p_reset"] = int(mx.get_peak_memory())
    x = mx.zeros((KNOWN // 4,), dtype=mx.float32)
    mx.eval(x)
    r["a1"] = act()
    r["p1"] = int(mx.get_peak_memory())
    mx.reset_peak_memory()
    r["p_reset2"] = int(mx.get_peak_memory())
    del x
    r["a2"] = act()
    r["c2"] = int(mx.get_cache_memory())
    mx.clear_cache()
    r["c3"] = int(mx.get_cache_memory())
    win = S.MemoryWindows("calibration")
    win.begin("prefill")
    s = mx.zeros((SPIKE // 4,), dtype=mx.float32)
    mx.eval(s)
    S.sync_streams()
    del s
    mx.clear_cache()
    win.close()
    cal = {"known_bytes": KNOWN, "spike_bytes": SPIKE, "tolerance_bytes": TOL, "mlx": mx.__version__, "readings": r,
           "spike": {"window": win.windows[-1].as_dict()}}
    cal["verdict"] = calibration_verdict(cal)
    return cal


class Bench:
    """The loaded model, the pool, the window helpers: everything that touches the GPU."""

    def __init__(self):
        import mlx.core as mx
        import m86_w2_teacher_forced as w2
        from mlx_vlm import apc as A
        from mlx_vlm import apc_serial as S
        from mlx_vlm import tq4_attention as t4
        from mlx_vlm.generate.common import PromptCacheState
        from mlx_vlm.speculative.drafters import load_drafter
        from mlx_vlm.utils import load
        self.mx, self.w2, self.A, self.S, self.PCS = mx, w2, A, S, PromptCacheState
        mx.set_memory_limit(MEMORY_LIMIT)
        mx.set_cache_limit(CACHE_LIMIT)
        self.model, processor = load(w2.MODEL)
        self.tok = getattr(processor, "tokenizer", processor)
        self.lm = self.model.language_model
        self.drafter = load_drafter(w2.DRAFTER, kind="mtp")[0]
        self.cells_selftest = w2.stamp(self.model, "m72_v1")
        t4.apply_to_model(self.model, t4.Tq4Mode("m72_v1", exact_verify_below=65536))
        self.manager = A.APCManager()
        self.pool = S.SerialSlotPool(self.manager, max_hot=4, limit_bytes=MEMORY_LIMIT, state_factory=PromptCacheState)
        self.meta = {"mlx": mx.__version__, "model_snapshot": w2.snapshot(w2.MODEL), "drafter_snapshot": w2.snapshot(w2.DRAFTER),
                     "self_test_cells": self.cells_selftest, "hook": "Tq4Mode('m72_v1', exact_verify_below=65536)",
                     "whole_clone_source_sha256": _source_sha(A._clone_prompt_cache_for_apc)}

    # ---- helpers
    def active(self) -> int:
        self.S.sync_streams()
        return int(self.mx.get_active_memory())

    def settle(self) -> int:
        gc.collect()
        self.mx.clear_cache()
        return self.active()

    def prefill(self, layout: str, ids: list):
        w2, mx = self.w2, self.mx
        w2.reset_request_state(self.lm)
        caches = w2.served_caches(self.lm, ("tq4",) if layout == "tq4" else ("native", CAP))
        w2.prefill(self.lm, caches, mx.array(ids)[None])
        if self.A.serial_cache_boundary(caches) != len(ids):
            raise RuntimeError(f"prefill left boundary {self.A.serial_cache_boundary(caches)} != {len(ids)}")
        return caches

    def compact_copy(self, layers):
        return self.A._clone_prompt_cache_for_apc(layers, compact=True)

    def floor_copy(self, layers):
        return self.A._clone_prompt_cache_for_apc(layers, min_capacity_tokens=CAP)

    def clear_store(self):
        with self.manager.lock:
            self.manager._exact_cache.clear()
            self.manager._exact_leases.clear()
        self.pool.slots.clear()
        self.settle()

    def window(self, fn):
        """Run `fn(windows)` as a served request scope (begin_request holds the cache limit at the reserve)."""
        win = self.S.MemoryWindows("i1")
        self.pool.begin_request(win)
        try:
            win.begin("admission")
            result = fn(win)
            win.close()
        finally:
            self.pool.finish_request()
        return result, [w.as_dict() for w in win.windows]

    def entry_key(self, tokens):
        with self.manager.lock:
            for k, e in self.manager._exact_cache.items():
                if e.token_ids == tuple(tokens):
                    return k, e
        return None, None

    def put_entry(self, tokens, layers, parked: bool):
        key = self.A._sequence_hash(tuple(tokens), EXTRA_HASH, self.manager.block_size)
        with self.manager.lock:
            self.manager._exact_cache[key] = self.A.APCExactCacheEntry(tuple(tokens), EXTRA_HASH, list(layers), parked=parked)
        return key

    def candidate(self, key, entry, n):
        from types import SimpleNamespace
        return SimpleNamespace(key=key, version=id(entry), prefix_len=n)

    def hot_slot(self, tokens, layers):
        state = self.PCS()
        state.update(list(tokens), layers)
        state.serial_apc_hash = EXTRA_HASH
        slot = self.S.HotSlot(state)
        self.pool.slots = [slot]
        return slot, state

    def generator(self) -> dict:
        from mlx_vlm.generate import ar
        return generator_record(ar.generate_step, "mtp", self.drafter)

    def continuation(self, cache, feed: list, sampling: dict, eos: set) -> list:
        from mlx_vlm.generate import ar
        mx, w2 = self.mx, self.w2
        w2.reset_request_state(self.lm)
        kw = {k: sampling[k] for k in ("temperature", "top_p", "top_k", "min_p")}
        if sampling.get("presence_penalty"):
            kw["presence_penalty"] = sampling["presence_penalty"]
        out = []
        snap = mtp_snapshot(self.drafter)
        for t, _ in ar.generate_step(mx.array(feed)[None], self.model, None, None, prompt_cache=cache,
                                     max_tokens=CONT_TOKENS, prefill_step_size=w2.CHUNK, draft_model=self.drafter,
                                     draft_kind="mtp", seed=CONT_SEED, **w2.KV, **kw):
            out.append(int(t))
            if out[-1] in eos:
                break
        self.last_mtp = mtp_since(self.drafter, snap)      # v0.2.6: this leg's drafted / accepted counts
        return out


def mtp_snapshot(drafter):
    """The drafter's lifetime speculative counters (`mlx_vlm.speculative.common.speculative_stats_snapshot`), or None
    when the generator exposes none (recorded `unavailable`)."""
    try:
        from mlx_vlm.speculative.common import speculative_stats_snapshot
    except ImportError:
        return None
    return speculative_stats_snapshot(drafter)


def mtp_since(drafter, snap):
    """{rounds, accepted, drafted} since `snap` (`speculative_stats_since`: None counts when no speculative round ran),
    or `unavailable` when the generator exposes no counters."""
    if snap is None:
        return "unavailable"
    from mlx_vlm.speculative.common import speculative_stats_since
    rounds, accepted, drafted = speculative_stats_since(drafter, snap)
    return {"rounds": rounds, "accepted": accepted, "drafted": drafted}


def _source_sha(fn) -> str | None:
    import inspect
    try:
        return sha256_bytes(inspect.getsource(fn).encode())
    except (OSError, TypeError):
        return None


def source_refs(layers):
    """Weak references to every source layer object (None when one cannot be weakly referenced: no evidence)."""
    import weakref
    try:
        return [weakref.ref(x) for x in layers]
    except TypeError:
        return None


def released(refs) -> bool | None:
    """True when every weakly referenced source layer is gone; None without references (no evidence)."""
    if not refs:
        return None
    return all(r() is None for r in refs)


def generator_record(fn, draft_kind: str, drafter) -> dict:
    """The continuation's generator, recorded per leg (v0.2.5: the shipped generator on both legs)."""
    return {"function": f"{getattr(fn, '__module__', None)}.{getattr(fn, '__qualname__', None)}",
            "source_sha256": _source_sha(fn), "draft_kind": draft_kind, "drafter": type(drafter).__name__}


def pick(windows: list, kind: str) -> dict | None:
    ws = [w for w in windows if w.get("kind") == kind]
    return ws[0] if len(ws) == 1 else None


def run_cell(b: Bench, layout: str, fx: dict, sampling: dict, eos: set, want_identity: bool) -> dict:
    """One (layout, boundary) cell: prefill, master checkpoint, known positive, four served conversions (+ 3(b))."""
    pids = fx["prompt_ids"]
    n = fx["boundary"]
    tokens = pids[:n]
    t0 = time.time()
    slot0 = b.prefill(layout, tokens)
    master = b.compact_copy(slot0)
    floor_l, compact_l = layer_bytes(slot0), layer_bytes(master)
    del slot0
    base = b.settle()
    cell = {"layout": layout, "boundary_id": fx["boundary_id"], "tokens": n, "prefill_s": round(time.time() - t0, 1),
            "layer_bytes": {"floor": floor_l, "compact": compact_l}, "baseline_active": base, "trials": {}}
    # -- the known positive: today's whole-cache restore, source unlinked inside the window
    holder = {"src": b.compact_copy(master)}
    src_l = layer_bytes(holder["src"])
    refs = source_refs(holder["src"])
    b.settle()

    def kp(win):
        win.begin("restore")
        out = b.floor_copy(holder["src"])
        holder["src"] = None
        gc.collect()
        holder["released"] = released(refs)     # v0.2.5: evidence, read inside the window, that the source is gone
        return out
    out, wins = b.window(kp)
    cell["known_positive"] = {"window": pick(wins, "restore"), "windows": wins, "source_layers": src_l,
                              "dest_layers": layer_bytes(out), "source_released": holder.get("released"),
                              "path": "apc._clone_prompt_cache_for_apc(min_capacity_tokens)"}
    del out
    b.settle()
    cell["known_positive"]["verdict"] = known_positive_verdict(cell["known_positive"])
    if cell["known_positive"]["verdict"]["void"]:
        return cell
    # -- compaction with release (scope 5's eviction), then the parked entry's expansion
    slot, state = b.hot_slot(tokens, b.floor_copy(master))
    src_l = layer_bytes(state.cache)
    b.settle()
    ok, wins = b.window(lambda win: b.pool.compact_slot(slot, release=True))
    key, entry = b.entry_key(tokens)
    t = {"window": pick(wins, "compact"), "windows": wins, "returned": bool(ok), "source_layers": src_l,
         "dest_layers": layer_bytes(entry.prompt_cache) if entry is not None else None, "path": KIND_PATH["compact_release"]}
    t["post_clear_active"] = b.settle()
    t["ownership"] = {"slot_in_pool": slot in b.pool.slots, "slot_cache_none": state.cache is None,
                      "parked_present": entry is not None and bool(entry.parked)}
    cell["trials"]["compact_release"] = t
    del slot, state
    if entry is not None:
        src_l = layer_bytes(entry.prompt_cache)
        cand = b.candidate(key, entry, n)
        restored, wins = b.window(lambda win: b.pool._expand(cand, tokens, CAP, EXTRA_HASH))
        t = {"window": pick(wins, "restore"), "windows": wins, "returned": restored is not None, "source_layers": src_l,
             "dest_layers": layer_bytes(restored) if restored is not None else None, "path": KIND_PATH["expand_parked"]}
        t["post_clear_active"] = b.settle()
        with b.manager.lock:
            t["ownership"] = {"entry_in_store": any(e is entry for e in b.manager._exact_cache.values()),
                              "entry_layers_empty": entry.prompt_cache == []}
        cell["trials"]["expand_parked"] = t
        del restored, cand
    del entry
    b.clear_store()
    # -- scope 2's compaction that keeps the slot
    slot, state = b.hot_slot(tokens, b.floor_copy(master))
    b.settle()
    ok, wins = b.window(lambda win: b.pool.compact_slot(slot, release=False))
    key, entry = b.entry_key(tokens)
    t = {"window": pick(wins, "compact"), "windows": wins, "returned": bool(ok), "source_layers": layer_bytes(state.cache)
         if state.cache is not None else None, "dest_layers": layer_bytes(entry.prompt_cache) if entry is not None else None,
         "path": KIND_PATH["compact_keep"]}
    t["post_clear_active"] = b.settle()
    t["ownership"] = {"slot_in_pool": slot in b.pool.slots, "slot_cache_none": state.cache is None,
                      "parked_present": entry is not None and bool(entry.parked)}
    cell["trials"]["compact_keep"] = t
    del slot, state, entry
    b.clear_store()
    # -- expansion of an interior checkpoint (copied, stays warm)
    key = b.put_entry(tokens, b.compact_copy(master), parked=False)
    _, entry = b.entry_key(tokens)
    src_l = layer_bytes(entry.prompt_cache)
    b.settle()
    cand = b.candidate(key, entry, n)
    restored, wins = b.window(lambda win: b.pool._expand(cand, tokens, CAP, EXTRA_HASH))
    t = {"window": pick(wins, "restore"), "windows": wins, "returned": restored is not None, "source_layers": src_l,
         "dest_layers": layer_bytes(restored) if restored is not None else None, "path": KIND_PATH["expand_interior"]}
    t["post_clear_active"] = b.settle()
    with b.manager.lock:
        t["ownership"] = {"entry_in_store": any(e is entry for e in b.manager._exact_cache.values()),
                          "entry_layers_intact": layer_bytes(entry.prompt_cache) == src_l}
    cell["trials"]["expand_interior"] = t
    del restored, cand, entry
    b.clear_store()
    if want_identity:
        cell["identity_3b"] = same_checkpoint(b, master, tokens, pids, sampling, eos)
    del master
    b.settle()
    return cell


def same_checkpoint(b: Bench, master, tokens: list, pids: list, sampling: dict, eos: set) -> dict:
    """3(b): OLD (whole-cache clone) and NEW (the pool's expansion of a parked copy) restore independent copies."""
    mx = b.mx
    old = b.floor_copy(b.compact_copy(master))
    key = b.put_entry(tokens, b.compact_copy(master), parked=True)
    _, entry = b.entry_key(tokens)
    new = b.pool._expand(b.candidate(key, entry, len(tokens)), tokens, CAP, EXTRA_HASH)
    del entry
    if new is None:
        return {"structure": [{"path": "", "what": "NEW expansion returned None"}], "ids": {"old": None, "new": None}}

    eq, used = byte_equal(mx)          # v0.2.5: bitwise, through byte views
    structure = deep_diff(old, new, eq, used=used)
    feed = pids[len(tokens):]
    gen = {"old": b.generator()}
    ids_old = b.continuation(old, feed, sampling, eos)
    mtp = {"old": getattr(b, "last_mtp", "unavailable")}
    del old
    b.settle()
    gen["new"] = b.generator()
    ids_new = b.continuation(new, feed, sampling, eos)
    mtp["new"] = getattr(b, "last_mtp", "unavailable")
    del new
    b.clear_store()
    return {"structure": structure, "compare": BYTE_COMPARE, "generator": gen, "mtp": mtp,
            "ids": {"old": ids_old, "new": ids_new}, "feed": feed, "seed": CONT_SEED,
            "old_path": "apc._clone_prompt_cache_for_apc(compact copy, min_capacity_tokens=262144)",
            "new_path": "SerialSlotPool._expand (parked copy)"}


def proof_old_pin(proof: dict) -> str | None:
    return (((proof.get("gitlinks") or {}).get("old") or {}).get("src/mlx-vlm"))


OLD_REPO = Path(__file__).resolve().parents[2] / "src" / "mlx-vlm"   # the stack's mlx-vlm submodule (its object store)


# v0.2.6: the shipped cache types the OLD reference copies, walked explicitly (their methods dispatch through the cache
# objects, which no name in `_clone_prompt_cache_for_apc` reaches statically)
REFERENCE_STARTS = ("mlx_vlm.apc:_clone_prompt_cache_for_apc", "mlx_vlm.models.cache:KVCache",
                    "mlx_vlm.models.cache:ArraysCache", "mlx_vlm.models.cache:CacheList",
                    "mlx_vlm.models.cache:PreallocKVCache", "mlx_vlm.turboquant:TurboQuantKVCache")


def merged_identity(starts, read_old, old_pin: str | None, package: str = "mlx_vlm") -> dict:
    """`source_identity` from every start (`module:name`), merged: the union of the compared items and of the unresolved
    dependencies; a start that cannot be imported is unresolved (never identical)."""
    import importlib
    items, unresolved = {}, set()
    for s in starts:
        mod, name = s.split(":")
        try:
            obj = getattr(importlib.import_module(mod), name)
        except (ImportError, AttributeError) as e:
            unresolved.add(f"{s}: cannot be imported ({type(e).__name__}: {e})")
            continue
        r = source_identity(obj, read_old, package=package, old_pin=old_pin)
        for i in r["items"]:
            items.setdefault(i["name"], i)
        unresolved.update(r["unresolved"])
    its = sorted(items.values(), key=lambda i: i["name"])
    differ = [i["name"] for i in its if i["old_sha256"] != i["new_sha256"] or i.get("binding_differs")]
    return {"old_pin": old_pin, "package": package, "starts": list(starts), "start": starts[0],
            "compared": [i["name"] for i in its], "items": its, "differ": differ, "unresolved": sorted(unresolved),
            "digest": source_digest(its), "identical": bool(its) and not differ and not unresolved,
            "method": "source_identity from each start, merged (v0.2.6: the shipped cache types walked explicitly)"}


def old_reference_proof(old_pin: str, old_repo: Path) -> dict:
    """The OLD reference's source-identity proof against the OLD pin, from the loaded NEW code (v0.2.5; v0.2.6: from
    `_clone_prompt_cache_for_apc` and the shipped cache types, both pins' bindings resolved)."""
    return merged_identity(REFERENCE_STARTS, git_show_reader(old_repo, old_pin), old_pin)


def cmd_run(a, reference_fn=None) -> int:
    out = Path(a.out)
    try:
        for p in (out, out.with_name(out.name + ".aborted.json")):
            if p.exists():
                raise Refused(f"{p} exists")
        proof, proof_sha = load_json_sha(a.proof)
        fdoc, fsha = load_json_sha(a.fixtures)
        bad = fixtures_problems(fdoc, proof_sha)
        fork_sha = _fork_sha()
        if fork_sha != proof_fork_pin(proof) or fork_sha != (fdoc.get("bindings") or {}).get("fork_sha"):
            bad.append(f"mlx_vlm resolves to {fork_sha[:12]}, not the proof's / fixtures' new fork pin")
        layouts = [x for x in a.layouts.split(",") if x]
        bids = [x for x in a.boundaries.split(",") if x]
        if not set(layouts) <= set(LAYOUTS) or not set(bids) <= set(BOUNDARIES):
            bad.append(f"--layouts {layouts} / --boundaries {bids}")
        old_pin = proof_old_pin(proof)
        if not old_pin:
            bad.append("the proof records no OLD src/mlx-vlm pin")
        if bad:
            raise Refused("; ".join(bad))
        # v0.2.5: the OLD reference must be source-identical to the OLD pin, proven before any GPU work, else refuse
        old_ref = (reference_fn or old_reference_proof)(old_pin, Path(getattr(a, "old_repo", None) or OLD_REPO))
        if not old_ref.get("identical"):
            raise Refused(f"the OLD reference is not source-identical to the OLD pin {old_pin[:12]}: differ "
                          f"{(old_ref.get('differ') or [])[:6]} (compared {len(old_ref.get('compared') or [])})")
        import m86_w2_teacher_forced as w2
        sampling = w2.deployed_params()
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from m86_w4_c1_identity import eos_ids
    except (Refused, OSError, ValueError, KeyError, ImportError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    rec = {"schema": SCHEMA_RUN, "bindings": {"proof_sha256": proof_sha, "fixtures_sha256": fsha, "fork_sha": fork_sha},
           "script_sha256": SCRIPT_SHA256, "started": now(), "layouts": layouts, "boundaries": bids,
           "sampling": sampling, "status": "running", "cells": [], "old_reference": old_ref}
    partial = out.with_suffix(".partial.json")
    rc = EXIT_PASS
    try:
        rec["calibration"] = calibrate()
        if rec["calibration"]["verdict"]["verdict"] != "PASS":
            rec["status"], rec["stopped"] = "void", "allocator calibration failed (the readout is redefined before the run)"
            rc = EXIT_VOID
        else:
            b = Bench()
            rec.update(meta=b.meta)
            eos = set(eos_ids(b.tok))
            fx = {p["boundary_id"]: p for p in fdoc["prompts"]}
            for layout in layouts:
                for bid in bids:
                    cell = run_cell(b, layout, fx[bid], sampling, eos, (layout, bid) == ID_CELL)
                    ident = cell.pop("identity_3b", None)
                    if ident is not None:
                        rec["identity_3b"] = ident
                    rec["cells"].append(cell)
                    print(json.dumps({"cell": f"{layout}/{bid}", "known_positive": cell["known_positive"]["verdict"],
                                      "trials": {k: (v.get("window") or {}).get("peak") for k, v in cell["trials"].items()}}),
                          flush=True)
                    partial.write_text(json.dumps(rec))
                    if cell["known_positive"]["verdict"]["void"]:
                        rec["status"], rec["stopped"] = "void", f"known positive void at {layout}/{bid}"
                        rc = EXIT_VOID
                        break
                if rc == EXIT_VOID:
                    break
            if rc == EXIT_PASS:
                rec["status"] = "complete"
    except Exception as e:  # noqa: BLE001 -- recorded, never a verdict
        rec["status"], rec["abort"] = "aborted", f"{type(e).__name__}: {e}"
        rc = EXIT_ABORT
    rec["finished"] = now()
    write_new(out if rc != EXIT_ABORT else out.with_name(out.name + ".aborted.json"), rec)
    partial.unlink(missing_ok=True)
    return rc


def cmd_analyze(a) -> int:
    out = Path(a.out)
    try:
        if out.exists():
            raise Refused(f"{out} exists")
        fdoc, fsha = load_json_sha(a.fixtures)
        run, rsha = load_json_sha(a.run)
        bad = fixtures_problems(fdoc)
        if run.get("schema") != SCHEMA_RUN or (run.get("bindings") or {}).get("fixtures_sha256") != fsha:
            bad.append("run record of another schema / fixtures")
        if bad:
            raise Refused("; ".join(bad))
    except (Refused, OSError, ValueError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    res = analyze(run)
    me = SCRIPT_SHA256
    # v0.2.5 reproducibility: the verdict's own script sha, each judged record's sha and the run's instrument sha (a run
    # from another instrument version is reported, not refused)
    write_new(out, {"schema": SCHEMA_VERDICT, "at": now(), "fixtures_sha256": fsha, "run_sha256": rsha,
                    "script_sha256": me, "records": {"fixtures": fsha, "run": rsha},
                    "instrument_sha256": {"run": run.get("script_sha256"), "fixtures": fdoc.get("script_sha256"),
                                          "verdict": me},
                    "other_instrument": sorted(k for k, v in (("run", run.get("script_sha256")),
                                                              ("fixtures", fdoc.get("script_sha256"))) if v != me),
                    "margin_bytes": M, **res})
    print(json.dumps({k: res.get(k) for k in ("verdict", "void", "fail")}))
    return VERDICT_RC[res["verdict"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m87_s1_transient", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("freeze")
    p.add_argument("--proof", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("run")
    p.add_argument("--proof", required=True)
    p.add_argument("--fixtures", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--layouts", default=",".join(LAYOUTS))
    p.add_argument("--boundaries", default=",".join(BOUNDARIES))
    p.add_argument("--old-repo", default=str(OLD_REPO),
                   help="the git repository holding the OLD mlx-vlm pin (default: the stack's src/mlx-vlm submodule)")
    p = sub.add_parser("analyze")
    p.add_argument("--fixtures", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return {"freeze": cmd_freeze, "run": cmd_run, "analyze": cmd_analyze}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
