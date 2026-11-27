"""opencode wrapped as the first M64 ArmAdapter (spec 5, 5.1; C165 2b / 2c / 2d).

Two configurations of one class:

  mode="tg1"  the existing tg1 path, unchanged: the tg1 carrier byte for byte, the tg1 label, compaction OFF, only the
              `primary` receipt kind. Every method either delegates to the function tg1 uses or reproduces its few lines;
              the parity tests (`test_m64_arm_oc_adapter.py`, `test_m64_arm_oc_parity.py`) pin that equality.
  mode="m64"  the M64 arm, label `opencode-v2-web-tg1c`: the tg1 carrier with exactly the enumerated differences
              (`M64_CARRIER_CHANGES`): compaction ON (the exposed context stays 262,144) and the shared SearXNG MCP server
              (D2). Everything else the spec keeps from tg1 is kept (subagent / execute / question / websearch denied,
              webfetch allowed with its deny patterns, retries OFF through the noretry plugin, toolbounds, datefreeze).
              Compaction requests are visible only in the session export (opencode 2.0.20 emits no event for them), so
              they are accounted from it (their tokens count to the task) and from the datefreeze receipts.

P371: this module owns every opencode specific (A11) and the tg1 constants the tg1 entry re-exports (`tg1_runner`):
carrier / plugin paths, the generation data and composite fields. It imports no search service: the entry injects one
(`run_oc_probe.py`); the M64 arm refuses to run (`ArmRefused`) while the service is the stub (`UnavailableSearchService`)."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

from . import arm_adapter as aa
from . import arm_runner as core
from . import arm_watchdog
from . import datefreeze, identity_closure as ic, opencode_export as ox, provenance
from . import proc_guard as pg
from . import run_config as rc
from . import structured_grade as sg
from . import token_turn_gate as tg
from . import toolchain
from . import toolwindows as tw
from .arm_adapter import Transcript, Usage  # noqa: F401  (re-exported for callers and tests)

REPO = Path(__file__).resolve().parents[2]
TG1_LABEL = "opencode-v2-web-tg1"
CARRIER = REPO / "benchmark/opencode_bench_v2_web_tg1.json"
PLUGIN = REPO / "benchmark/opencode_plugins/toolbounds.js"
DATEFREEZE_PLUGIN = REPO / "benchmark/opencode_plugins/datefreeze.js"
TOOLWINDOWS_PLUGIN = REPO / "benchmark/opencode_plugins/toolwindows.js"           # M64 only (A4)
# P311-lite: the non-Python inputs of the generation identity (plugins and the carrier the probe writes); the Python
# part is the static import closure of the entry (`bench.identity_closure`).
GENERATION_DATA = (
    "benchmark/opencode_plugins/toolbounds.js",
    "benchmark/opencode_plugins/noretry.js",
    "benchmark/opencode_plugins/datefreeze.js",          # P364: the date the model is shown
    "benchmark/opencode_bench_v2_web_tg1.json",
)
# M76 B4b-1: the tg2 configuration of the tg1 mode — tg1's carrier (generated as its own target) under the tg2 label.
TG2_LABEL = "opencode-v2-web-tg2"
TG2_CARRIER = REPO / "benchmark/opencode_bench_v2_web_tg2.json"
TG2_GENERATION_DATA = GENERATION_DATA[:3] + ("benchmark/opencode_bench_v2_web_tg2.json",)
# S26 erratum 5 (Sol P18): `bench.tg2_gradle_home` is resolved by name (never in the shared tg1 / oc import-time closure), so its
# bytes enter tg2's `probe_code_sha256` as identity data; tg1's closure and data are unchanged.
TG2_GRADLE_HOME_SOURCE = "benchmark/bench/tg2_gradle_home.py"
TG1_FAMILY = (TG1_LABEL, TG2_LABEL)                 # the labels that run the tg1 plugin set (`provenance.TG1_FAMILY`)
# The fields of the pairing composite shared by every arm (spec 4); model-specific identity is separate (arm identity).
GENERATION_FIELDS = (
    "probe_code_sha256", "scaffold_policy_sha256", "opencode_version", "opencode_exe_sha256",
    "opencode_bench_config_sha256", "carrier_source_sha256", "agent_system_sha256", "polyglot_sha",
    "sampling_profile",
)
M64_LABEL = "opencode-v2-web-tg1c"
REMOVED_TOOLS = ("subagent", "execute", "question", "websearch")
# Spec 5.1, the whole of it: the M64 carrier = the tg1 carrier + these, nothing else. (key, tg1 value, M64 value)
M64_CARRIER_CHANGES = (("compaction.auto", False, True), ("mcp.searxng", None, "shared search service"))
SNAPSHOT_OWED = ("dependency_tree", "bottle_sha256", "tool_schemas")        # build step 6 (snapshot / adoption tooling)
PLUGINS = ("noretry.js", "toolbounds.js", "datefreeze.js")
PLUGINS_M64 = PLUGINS + ("toolwindows.js",)
TRANSPORT_CAUSES = ("server_error", "connection", "dropped_stream", "timeout")
OPENCODE_CONFIG_CONTENT = "OPENCODE_CONFIG_CONTENT"
ATTEMPT_HEADER = "X-Bench-Attempt"


def generation_fields(ident):
    """The composite's inputs from an identity dict; an absent key fails closed (a present None is a value)."""
    missing = [k for k in GENERATION_FIELDS if k not in ident]
    if missing:
        raise ValueError("generation identity field absent: " + ", ".join(missing))
    return {k: ident[k] for k in GENERATION_FIELDS}


def p311_generation_identity_sha256(ident):
    """The tg1 pairing composite (P311 recipe, unchanged): sha256 of the canonical JSON of the shared fields."""
    return hashlib.sha256(json.dumps(generation_fields(ident), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def tool_bounds_rejections(export):
    return sum(
        part.get("type") == "tool"
        and part.get("name") == "shell"
        and part.get("state", {}).get("status") == "error"
        and "M62_TOOL_BOUND:"
        in str(part.get("state", {}).get("error", {}).get("message", ""))
        for message in export["messages"]
        for part in message.get("content", [])
        if isinstance(part, dict)
    )


def m64_evidence(receipts="required", item_barrier="on"):
    """The `m64-oc-tg1` evidence policy (plan 3.2): worker receipts `required` and the item barrier `on` (the chain core
    answers the barrier files, runs `ChainHooks` and the web evidence at it). `required` refuses before any spawn while the
    worker's receipt endpoint does not exist (P372); tests bind `absent` / fakes explicitly."""
    return rc.EvidencePolicy(namespace="transcripts/oc", web_evidence=True, final_tree=True,
                             worker_receipts=receipts, item_barrier=item_barrier)


def m64_template():
    """The `m64-oc-tg1` configuration's static policy: watchdog on, compaction accounted (plan 3.2). The tool-window
    source is the start / end receipts of `toolwindows.js` merged with the completed `tool_use` events (A4), identified
    by the plugin's sha."""
    toolwindows = hashlib.sha256(TOOLWINDOWS_PLUGIN.read_bytes()).hexdigest()
    return rc.PolicyTemplate(config_id="m64-oc-tg1", langs=("python", "go"),
                             watchdog=rc.watchdog_on(limit_s=arm_watchdog.LIMIT_S, grace_s=arm_watchdog.GRACE_S,
                                                     toolwindows_sha256=toolwindows),
                             compaction="on_accounted")


def _tg2_gradle_home():
    """S26 §3: `bench.tg2_gradle_home`, imported by name (the tg1 / oc probe closures hold no tg2 module)."""
    import importlib
    return importlib.import_module(__package__ + ".tg2_gradle_home")


class TransportFailure(tg.TransportAbort):
    """A serving fault observed through the client's own error event (spec 8.3): an incident, retried by the chain,
    never a score. `cause` is the coarse class the client's error shape maps to; the chain adds worker identity."""

    def __init__(self, cause, message):
        super().__init__(message)
        self.cause = cause


def classify_error(error):
    """Coarse transport cause of one client error event, or None (not a registered transport shape)."""
    if not isinstance(error, dict):
        return None
    kind, status, message = error.get("type"), error.get("status"), error.get("message")
    if kind == "provider.transport":
        return "connection"
    if kind == "provider.invalid-output":
        return "dropped_stream"
    if isinstance(kind, str) and "timeout" in kind:
        return "timeout"
    if kind == "provider.internal" or (type(status) is int and status >= 500):
        return "server_error"
    shape = tg.own_abort_shape(error)
    if shape == "fetch":
        return "dropped_stream"
    if shape == "unable":
        return "connection"
    return None


class OfflineTestSearchService(aa.SearchService):
    """TESTS ONLY: the M64 configuration without a search service (no `mcp` block), for contract runs that must not
    depend on D2. Never usable by a real run: the arm records `search_is_offline_test` in its manifest."""
    available = True
    offline_test = True

    def require(self):
        return self

    def mcp_entry(self, client):
        return None


def m64_carrier_doc(base, entry):
    """The M64 carrier document: `base` (the tg1 carrier) with exactly `M64_CARRIER_CHANGES` applied. Refuses a base
    that is not the tg1 carrier shape (so a changed base can never smuggle an unenumerated difference in)."""
    doc = copy.deepcopy(base)
    if doc.get("compaction") != {"auto": False}:
        raise aa.ArmContractError("the tg1 carrier must have exactly compaction {auto: false} to derive the M64 carrier")
    if "mcp" in doc:
        raise aa.ArmContractError("the tg1 carrier already has an mcp block")
    if dict(action="websearch", resource="*", effect="deny") not in doc.get("permissions", []):
        raise aa.ArmContractError("hosted websearch must already be denied in the tg1 carrier (C165 2d)")
    doc["compaction"] = {"auto": True}
    if entry is not None:
        doc["mcp"] = {"searxng": entry}
    return doc


class OcStream(tg.EventStream):
    """The tg1 event stream (the gate sees exactly what it sees today) plus the spec 5 normalized event list."""

    def __init__(self, gate, on_complete=None):
        super().__init__(gate, on_complete)
        self.normalized = []
        self.tool_windows = []
        self.compaction_events = []        # (after_request, info), filled at reconcile from the session export
        self.late_finishes = {}            # request_seq -> Usage of a request the live events never closed (reconcile)
        self.terminal_shape = None
        self.toolwindows = None            # `toolwindows.Receipts` (M64, bound per item by `OpencodeArm.bind_stream`)
        self.completed_calls = set()       # call ids of the completed `tool_use` events
        self.unexecuted_calls = set()      # ... of those the toolbounds plugin rejected before any window hook ran

    def accept(self, e):
        super().accept(e)
        kind = e.get("type")
        part = e.get("part") or {}
        if kind == "step_start":
            self.normalized.append(aa.NormalizedEvent.request_start(len(self.starts)))
        elif kind == "tool_use":
            state = part["state"]
            start, end = state["time"]["start"] / 1000.0, state["time"]["end"] / 1000.0
            self.normalized.append(aa.NormalizedEvent.tool(len(self.starts), part["tool"], state["input"],
                                                           state["status"], start=start, end=end))
            self.tool_windows.append((start, end, part["tool"]))
            self.completed_calls.add(part["id"])
            if state["status"] == "error" and str(state.get("error", "")).startswith("M62_TOOL_BOUND:"):
                self.unexecuted_calls.add(part["id"])
        elif kind == "step_finish":
            t = part["tokens"]
            self.normalized.append(aa.NormalizedEvent.request_finish(len(self.starts), Usage(
                input=t["input"], cache_read=t["cache"]["read"], cache_write=t["cache"]["write"],
                output=t["output"], reasoning=t["reasoning"])))
        elif kind == "error":
            self.normalized.append(aa.NormalizedEvent.error(e["error"]))


class OpencodeArm(aa.ArmAdapter):
    captures_export_to_file = True              # P603: `transcript(capture_path=…)` writes the export to a file
    arm_id = "oc"
    tool = "opencode"
    label = M64_LABEL
    GENERATION_FIELDS = GENERATION_FIELDS
    date_receipt_key = "datefreeze"
    native_client_cuts = ("client_inactivity",)
    removed_tools = REMOVED_TOOLS

    pinned_version = "2.0.20"
    receipt_class_rules = dict(task="required", compaction="required", auxiliary="forbidden")   # 2.0.20 sends tools always
    supports_attempt_header = True          # `providers.<id>.settings.headers` reaches every request (verified on 2.0.20)

    def __init__(self, p=None, *, mode="m64", search=None, p426=False, scaffold="tg1", gradle_home=None):
        if mode not in ("tg1", "m64"):
            raise aa.ArmContractError(f"unknown opencode arm mode {mode!r}")
        if p426 and mode != "tg1":
            raise aa.ArmContractError("p426 is a tg1 mode (the M64 arm already stamps its transport cause)")
        if scaffold not in ("tg1", "tg2") or (scaffold == "tg2" and mode != "tg1"):
            raise aa.ArmContractError(f"scaffold {scaffold!r} is not a corpus of the tg1 mode")
        self.p, self.mode = p, mode
        self.p426 = bool(p426)             # B2 spec 2: tg1 under the P426 evidence policy (cause stamp, request evidence on abort)
        self.search = search if search is not None else aa.UnavailableSearchService()
        self.m64 = mode == "m64"
        self.tg2 = scaffold == "tg2"       # M76 B4b-1: the tg2 carrier and label; everything else is the tg1 mode's
        if gradle_home is not None and not self.tg2:
            raise aa.ArmContractError("a Gradle home is bound to the tg2 arm only")
        # S26 §3: the tg2 Gradle home (`bench.tg2_gradle_home`): injected, or resolved by name for a tg2 arm — never a import-time
        # import, so no tg2 module enters the shared tg1 / oc closure (test_p371_closures)
        self.gradle_home = gradle_home if gradle_home is not None or not self.tg2 else _tg2_gradle_home()
        self.plugin_names = PLUGINS_M64 if self.m64 else PLUGINS
        self.label = M64_LABEL if self.m64 else (TG2_LABEL if self.tg2 else TG1_LABEL)
        self.receipt_kinds = ("primary", "compaction") if self.m64 else ("primary",)
        self.account_compaction = self.m64
        self.scaffold_outcomes = ("compaction_failed",) if self.m64 else ()
        self.watchdog_enabled = self.m64
        self.report_gate_on_abort = self.m64 or self.p426
        self.report_requests_on_abort = self.p426      # the abort stamp adds `request_usage`, `session_id`, `in_flight`
        self._pinned = {}

    @property
    def search_is_offline_test(self):
        return bool(getattr(self.search, "offline_test", False))

    @property
    def generation_data(self):
        """Non-Python inputs of the generation identity: the tg1 set (plugins, the tg1 carrier = the base the M64
        carrier derives from); the M64 transform itself is Python and is in the import closure. tg2: the plugins + its carrier."""
        return TG2_GENERATION_DATA if self.tg2 else GENERATION_DATA

    @property
    def identity_data(self):
        """The data of `probe_code_sha256`: `generation_data`, plus (tg2 only) `bench/tg2_gradle_home.py` (S26 erratum 5)."""
        return tuple(self.generation_data) + ((TG2_GRADLE_HOME_SOURCE,) if self.tg2 else ())

    @property
    def carrier(self):
        """The carrier this configuration runs (read at call time, so a test patching the module constant reaches it)."""
        return TG2_CARRIER if self.tg2 else CARRIER

    @property
    def family_label(self):
        """The plugin-set label the provenance checks take: the tg1 family's own label (tg1 / tg2); M64 keeps tg1's check."""
        return TG2_LABEL if self.tg2 else TG1_LABEL

    # ---------------------------------------------------------------- identity / provenance
    def selection(self, system_file=None):
        p = self.p
        if not self.m64:
            return p._carrier_selection(self.label, system_file, source=self.carrier)
        if self.search_is_offline_test:
            entry = None
        else:
            entry = self.search.mcp_entry("opencode")
            if not isinstance(entry, dict) or not entry:
                raise aa.ArmRefused("the shared search service gave no client-native MCP entry for opencode (C165 2d)")
        base_bytes = CARRIER.read_bytes()
        doc = m64_carrier_doc(json.loads(base_bytes), entry)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "opencode_bench_v2_web_tg1c.json"
            source.write_bytes(json.dumps(doc, sort_keys=True, indent=2).encode())
            sel = p._carrier_selection(self.label, system_file, source=source)
        sel["source"] = CARRIER
        sel["fields"] = {**sel["fields"],
                         "carrier_source": (CARRIER.relative_to(REPO).as_posix() if CARRIER.is_relative_to(REPO)
                                            else p._portable(CARRIER)),
                         "carrier_source_sha256": hashlib.sha256(base_bytes).hexdigest(),
                         "carrier_transform": "opencode-v2-web-tg1c",
                         "carrier_changes": json.dumps([list(c) for c in M64_CARRIER_CHANGES])}
        return sel

    def snapshot(self):
        p = self.p
        binary = Path(p._require_opencode_bin())
        sel = self.selection()
        fields = dict(
            label=self.label, version=p.PINNED_OPENCODE_VERSION_V2, exe_sha256=p._sha_of(binary),
            plugins={name: p._sha_of(REPO / "benchmark/opencode_plugins" / name) for name in sorted(self.plugin_names)},
            carrier_sha256=sel["fields"]["opencode_bench_config_sha256"],
            carrier_source_sha256=sel["fields"]["carrier_source_sha256"],
            env_policy=p.SCAFFOLD_ENV_POLICY_V2, receipt_kinds=list(self.receipt_kinds),
            compaction="on" if self.m64 else "off", removed_tools=list(self.removed_tools),
            search_service="shared-searxng-mcp" if self.m64 and not self.search_is_offline_test else None)
        return aa.Snapshot(tool=self.tool, fields=fields, complete=False, missing=SNAPSHOT_OWED)

    def generation_identity_sha256(self, fields):
        """tg1 mode keeps the P311 composite (no arm in it); the M64 arm joins the arm id (spec 4)."""
        return aa.ArmAdapter.generation_identity_sha256(self, fields) if self.m64 else p311_generation_identity_sha256(fields)

    def identity(self, *, selection, universe_sha, version, binary, inject=None, inject_addendum_sha256=None):
        """The pre-P371 tg1 identity recipe with this arm's label, plus (M64 only) the arm's own policy keys. In tg1 mode
        the policy equals the pre-P371 `tg1_runner.identity` policy. `inject_addendum_sha256` is the corpus prompt's."""
        p = self.p
        if inject and not inject_addendum_sha256:
            raise aa.ArmContractError("an inject identity needs the corpus prompt addendum sha256")
        gate, hygiene = core.effective_policy(inject)
        label = (self.label + "-inject:" + inject) if inject else self.label
        policy = dict(
            gate=gate, hygiene=hygiene,
            toolbounds_sha256=p._sha_of(PLUGIN), noretry_sha256=p._sha_of(p.NORETRY_PLUGIN),
            datefreeze_sha256=p._sha_of(DATEFREEZE_PLUGIN),
            carrier_sha256=selection["fields"]["opencode_bench_config_sha256"],
            universe_sha256=universe_sha, grader_version=sg.VERSION, grader_timeout_s=sg.TIMEOUTS,
            grade_join_timeout_s=core.grade_join_timeout_s(sg.TIMEOUTS),
            plugin_proof="GET /api/integration awaits Plugin.awaitActivation",
            env=p.SCAFFOLD_ENV_POLICY_V2, scaffold=label)
        policy["toolchain"] = toolchain.current()
        if self.m64:
            policy["arm"] = dict(arm=self.arm_id, compaction="on", receipt_kinds=list(self.receipt_kinds),
                                 removed_tools=list(self.removed_tools),
                                 search_service="shared-searxng-mcp" if not self.search_is_offline_test else None,
                                 watchdog=dict(limit_s=arm_watchdog.LIMIT_S, grace_s=arm_watchdog.GRACE_S))
        if inject:
            policy["inject"] = dict(kind=inject, prompt_addendum_sha256=inject_addendum_sha256)
        if self.tg2 and self.gradle_home is not None:  # S26 §3: the bench-owned Gradle home every tg2 Java item finds
            policy["gradle_user_home"] = self.gradle_home.identity_policy()
        entry = Path(p.__file__).resolve().relative_to(REPO.resolve()).as_posix()
        result = dict(
            scaffold=label, policy=policy,
            scaffold_policy_sha256=hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest(),
            probe_code_sha256=ic.closure_sha256(entry, REPO, data=self.identity_data),
            opencode_version=version, opencode_exe_sha256=p._sha_of(binary))
        if inject:
            result["inject"] = dict(kind=inject, policy=dict(gate=gate, hygiene=hygiene),
                                    prompt_addendum_sha256=inject_addendum_sha256)
        return result

    def manifest_fields(self):
        return dict(arm=self.arm_id, tool=self.tool, label=self.label,
                    compaction="on" if self.m64 else "off",
                    search_service=("shared-searxng-mcp" if self.m64 and not self.search_is_offline_test else None),
                    search_is_offline_test=self.search_is_offline_test,
                    receipt_kinds=list(self.receipt_kinds), watchdog=self.watchdog_enabled)

    def row_fields(self, *, version, rc, artifacts, sha_of, portable):
        """The opencode-named row fields tg1 writes, from one finished item."""
        return dict(
            opencode_version=version, opencode_rc=rc,
            events_path=portable(artifacts["events"]), datefreeze_path=portable(artifacts["datefreeze"]),
            transcript_path=portable(artifacts["export"]),
            evidence_sha256={k: sha_of(v) for k, v in artifacts.items()},
            stderr_path=portable(artifacts["stderr"]),
            **({"toolwindows_path": portable(artifacts["toolwindows"])} if "toolwindows" in artifacts else {}))

    # ---------------------------------------------------------------- run construction
    def declared_model(self, selection, model):
        carrier = json.loads(selection["bytes"])
        datefreeze.refuse_websocket(carrier)             # P364: the hooks are transport-neutral; WebSocket is untested
        declared = carrier["providers"]["mlx-local"]["models"].get(model)
        if declared is None:
            raise tg.TransportAbort("model absent from tg1 carrier")
        return declared, carrier["providers"]["mlx-local"]["settings"]["baseURL"]

    def require_binary(self):
        return self.p._require_opencode_bin()

    def preflight(self, *, selection, path=None, router=None, limit=None, model=None, exe_sha=None):
        """A4-equivalent: the session-pinning receipt for THIS carrier (the receipt records the carrier sha)."""
        return self.p._a4_receipt(path, router, limit, model, exe_sha,
                                  selection["fields"]["opencode_bench_config_sha256"])

    def seed_overlay(self, model, seed, *, attempt=None, max_tokens=None):
        overlay = self.p._seed_overlay(model, seed)
        if max_tokens is not None:
            # S30 R4 rehearsal only (`--inject-runaway-item`): the one injected item's requests carry a lowered max_tokens
            overlay["providers"]["mlx-local"]["models"][model]["body"]["max_tokens"] = int(max_tokens)
        if attempt is not None:
            # R3 / R31: the correlation header for the worker receipts, on EVERY request of the model (task and compaction).
            # Model level, not `settings`: the destination proof refuses any non-file document that declares settings.
            overlay["providers"]["mlx-local"]["models"][model]["headers"] = {ATTEMPT_HEADER: attempt.header}
        return overlay

    def valid_frozen_date(self, date):
        return datefreeze.valid(date)

    def overlay_sha(self, env):
        """sha256 of the SEED overlay in `env`: the attempt-correlation header is evidence, not generation, so it is
        stripped first (the chain validates the row against the pure seed overlay's hash)."""
        raw = env[OPENCODE_CONFIG_CONTENT]
        overlay = json.loads(raw)
        for entry in overlay.get("providers", {}).get("mlx-local", {}).get("models", {}).values():
            if ATTEMPT_HEADER in entry.get("headers", {}):
                del entry["headers"][ATTEMPT_HEADER]
                if not entry["headers"]:
                    del entry["headers"]
                raw = json.dumps(overlay, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()

    def verify_item_env(self, env, paths, frozen_date):
        """P364: the spawn env must name exactly this item's frozen date and receipt file."""
        if frozen_date is not None and (env.get(datefreeze.ENV_DATE) != frozen_date
                                        or env.get(datefreeze.ENV_RECEIPTS) != str(paths["datefreeze"])):
            raise tg.TransportAbort("P364: the spawn env does not name this item's frozen date and receipt file")
        if self.m64 and "toolwindows" in paths and env.get(tw.ENV_RECEIPTS) != str(paths["toolwindows"]):
            raise tg.TransportAbort("A4: the spawn env does not name this item's tool-window receipt file")

    def make_run_dir(self, workdir, run_id, selection):
        p = self.p
        run_dir = p._make_run_dir(workdir, run_id, selection)
        shutil.copyfile(PLUGIN, run_dir / "cfg/opencode/plugins/toolbounds.js")
        shutil.copyfile(DATEFREEZE_PLUGIN, run_dir / "cfg/opencode/plugins/datefreeze.js")
        if self.m64:
            shutil.copyfile(TOOLWINDOWS_PLUGIN, run_dir / "cfg/opencode/plugins/toolwindows.js")
        self._pinned = dict(toolwindows=p._sha_of(TOOLWINDOWS_PLUGIN) if self.m64 else None, noretry=p._sha_of(p.NORETRY_PLUGIN), toolbounds=p._sha_of(PLUGIN),
                            datefreeze=p._sha_of(DATEFREEZE_PLUGIN),
                            carrier_source=selection["fields"]["carrier_source_sha256"],
                            system=selection["fields"].get("agent_system_sha256"),
                            source_path=selection["source"], system_path=selection["system_path"])
        return run_dir

    def build_env(self, run_dir, scratch, overlay, *, receipts, frozen_date, toolwindow_receipts=None, attempt=None):
        env = self.p._opencode_env(run_dir, scratch, overlay, frozen_date=frozen_date, receipts=receipts)
        if self.tg2:                                   # S26 §3: the prefilled Gradle home, or the item never starts
            if self.gradle_home is None:
                raise aa.ArmContractError("tg2 Gradle home: none is bound to the tg2 arm")
            problems = self.gradle_home.check_problems()
            if problems:
                raise aa.ArmContractError(f"tg2 Gradle home: {problems[0]}")
            env["GRADLE_USER_HOME"] = str(self.gradle_home.folder())
        if self.m64 and toolwindow_receipts is not None:
            if attempt is None:
                raise aa.ArmContractError("the tool-window receipts need the item attempt's id")
            env.update(tw.env_for(attempt.attempt_id, toolwindow_receipts))
        return env

    def verify_env(self, env, run_dir, selection, overlay):
        """P151/P364: the hashed carrier + the three hashed plugins + exactly the seed overlay, the frozen date, a receipt
        path outside the config dir; then the source files must still hash to what the run dir was built from. The
        tg1 plugin-set check (`scaffold=` the tg1 label) is the right check for both modes: the plugin set is shared."""
        p, pin = self.p, self._pinned
        provenance.opencode_v2_env_check(
            env, run_dir, selection["fields"]["opencode_bench_config_sha256"], pin["noretry"], overlay,
            scaffold=self.family_label, toolbounds_sha=pin["toolbounds"], datefreeze_sha=pin["datefreeze"],
            toolwindows_sha=pin["toolwindows"])
        if (p._sha_of(pin["source_path"]) != pin["carrier_source"]
                or (self.m64 and p._sha_of(TOOLWINDOWS_PLUGIN) != pin["toolwindows"])
                or p._sha_of(PLUGIN) != pin["toolbounds"] or p._sha_of(p.NORETRY_PLUGIN) != pin["noretry"]
                or p._sha_of(DATEFREEZE_PLUGIN) != pin["datefreeze"]
                or pin["system_path"] and p._sha_of(pin["system_path"]) != pin["system"]):
            raise tg.TransportAbort("tg1 input provenance drift")

    def discover(self, scratch, env, *, model, run_dir, binary, overlay, runner, check_version=False):
        """(version or None, destination) with no model request: `--version` (when asked) and the destination proof,
        including that every plugin loaded (the tg1 proof; the M64 policy check differs only by compaction ON)."""
        p = self.p
        version = None
        if check_version:
            result = runner([binary, "--version"], cwd=scratch, env=env, capture_output=True, text=True, timeout=30,
                            stdin=subprocess.DEVNULL)
            version = p._parse_version(result.stdout)
            if result.returncode or version != "2.0.20":
                raise tg.TransportAbort("tg1 requires pinned opencode 2.0.20")
        logged = {**env, "OPENCODE_PRINT_LOGS": "1"}
        if not self.m64:
            return version, provenance.opencode_v2_destination(scratch, logged, model, run_dir, binary, overlay,
                                                               scaffold=self.family_label, runner=runner)
        self._check_m64_carrier(run_dir)
        base = provenance.opencode_v2_destination(scratch, env, model, run_dir, binary, overlay, scaffold=None,
                                                  runner=runner)
        self._prove_plugins(scratch, logged, run_dir, binary, runner)
        return version, base

    def _check_m64_carrier(self, run_dir):
        doc = json.loads((Path(run_dir).resolve() / "cfg/opencode/opencode.json").read_text())
        deny = lambda action: dict(action=action, resource="*", effect="deny") in doc.get("permissions", [])   # noqa: E731
        if (doc.get("compaction", {}).get("auto") is not True
                or doc.get("agents", {}).get("title", {}).get("disabled") is not True
                or not all(deny(a) for a in self.removed_tools)):
            raise provenance.ServedConfigError(
                "M50 tripwire: M64 title/compaction/execute/subagent/question/websearch policy differs")
        if ("mcp" in doc) == self.search_is_offline_test:
            raise provenance.ServedConfigError("M50 tripwire: M64 carrier mcp block differs from the search service")

    def _prove_plugins(self, scratch, env, run_dir, binary, runner):
        """Pinned 2.0.20 `integration.list` awaits plugin activation (`config.get` does not): every plugin of the set must
        be on disk at the repository sha and logged as loaded (the proof tg1 performs)."""
        def refuse(reason):
            raise provenance.ServedConfigError("M50 tripwire: " + reason)

        config = Path(run_dir).resolve() / "cfg/opencode/opencode.json"
        activation = runner([str(binary), "api", "GET", "/api/integration", "--standalone"], cwd=str(scratch), env=env,
                            capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        if activation.returncode:
            refuse(f"M64 plugin activation discovery exit {activation.returncode}")
        if "failed to load plugin" in activation.stderr:
            refuse("M64 plugin activation log records a failed plugin load")
        for name in sorted(self.plugin_names):
            plugin = config.parent / "plugins" / name
            source = REPO / "benchmark/opencode_plugins" / name
            if not plugin.is_file() or self.p._sha_of(plugin) != self.p._sha_of(source):
                refuse("M64 plugin missing or sha differs: " + name)
            loaded = False
            for line in activation.stderr.splitlines():
                try:
                    fields = dict(t.split("=", 1) for t in shlex.split(line) if "=" in t)
                except ValueError:
                    continue
                if (fields.get("msg") == "loading plugin" and fields.get("role") == "server"
                        and fields.get("id") == str(plugin.resolve())):
                    loaded = True
            if not loaded:
                refuse("M64 plugin load proof missing: " + name)

    def command(self, binary, model, prompt):
        return [binary, "run", "--standalone", "--model", "mlx-local/" + model, "--format", "json", "--title",
                "probe", prompt]

    def evidence_suffixes(self):
        suffixes = {"events": ".events.jsonl", "stderr": ".stderr.txt", "export": ".json",
                    "datefreeze": ".datefreeze.jsonl"}
        if self.m64:
            suffixes["toolwindows"] = ".toolwindows.jsonl"          # A4: the plugin's start / end receipts
        return suffixes

    def guard_roots(self, work, env, private):
        return [work, env["TMPDIR"], private]

    # ---------------------------------------------------------------- stream, transcript, reconciliation
    def new_stream(self, gate, on_complete):
        return OcStream(gate, on_complete)

    def events(self, stream):
        merged = list(stream.normalized)
        for seq, usage in sorted(stream.late_finishes.items()):
            last = max((i for i, e in enumerate(merged) if e.request_seq == seq), default=len(merged) - 1)
            merged.insert(last + 1, aa.NormalizedEvent.request_finish(seq, usage))
        for after, info in sorted(stream.compaction_events, key=lambda x: x[0]):
            at = max((i + 1 for i, e in enumerate(merged) if e.kind == "request_finish" and e.request_seq <= after),
                     default=0)
            merged.insert(at, aa.NormalizedEvent.compaction(max(after, 1), info))
        if stream.terminal_shape is not None:
            merged.append(aa.NormalizedEvent.terminal(stream.terminal_shape))
        return merged

    def transcript(self, guard, env, work, stream, binary, raw_sink=None, capture_path=None):
        """The client's session export. With `capture_path` (P603) the export's stdout goes to that regular FILE, never a pipe (a
        piped capture lost its tail at exactly 64 KiB when the client exited), and an unparsable capture is exported once more
        into the same file (the cut capture's size and sha256 go to stderr); a second unparsable capture aborts as before."""
        argv = [binary, "session", "export", stream.session_id or "", "--standalone"]

        def once(export_env, timeout):
            if capture_path is None:
                return guard.run_grader(argv, cwd=work, env=export_env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                        timeout=timeout)
            with open(capture_path, "w") as out:
                done = guard.run_grader(argv, cwd=work, env=export_env, stdin=subprocess.DEVNULL, stdout=out,
                                        stderr=subprocess.PIPE, text=True, timeout=timeout)
            return subprocess.CompletedProcess(done.args, done.returncode, Path(capture_path).read_text(), done.stderr)

        for attempt in (1, 2):
            exported, _ = ox.run_export(once, env, timeout=120)       # P273: logged-lock retry
            if raw_sink is not None:
                raw_sink(exported.stdout or "")
            if exported.returncode:
                raise tg.TransportAbort("session export failed: " + ox.export_failure_tail(exported.stderr))
            try:
                doc = json.loads(exported.stdout)
            except ValueError as exc:
                if capture_path is None or attempt == 2:
                    raise tg.TransportAbort("unparsable session export") from exc
                body = (exported.stdout or "").encode()
                print(f"P603: unparsable session export capture ({len(body)} bytes, sha256 "
                      f"{hashlib.sha256(body).hexdigest()}): exporting once more", file=sys.stderr, flush=True)
                continue
            return Transcript(raw=exported.stdout or "", doc=doc)

    def final_boundary(self, transcript):
        return len([m for m in transcript.doc.get("messages", [])
                    if m.get("type") == "assistant" and not m.get("error")])

    def reconcile(self, stream, transcript, receipts, rc, outcome):
        doc = transcript.doc
        try:
            # S30: only a `p426_continue` probe (its chain promotes) ends the registered runaway shape as a candidate
            summary = tg.reconcile(stream, doc, rc, outcome, compaction_failed="compaction_failed" in self.scaffold_outcomes,
                                   runaway_candidate=self.p426)
        except tg.TransportAbort as exc:
            causes = [classify_error(e) for e in stream.errors]
            if stream.errors and all(causes):
                raise TransportFailure(causes[0], str(exc)) from exc
            raise
        for seq, message_id in enumerate(stream.starts, 1):        # the final request usually has no live step_finish
            values = stream.gate.usage.get(message_id)
            if values is not None and not any(e.kind == "request_finish" and e.request_seq == seq
                                              for e in stream.normalized):
                output, reasoning, inp, read, write = values
                stream.late_finishes[seq] = Usage(input=inp, cache_read=read, cache_write=write, output=output,
                                                  reasoning=reasoning)
        compaction, extra = [], {}
        if self.account_compaction:
            compaction = self._compaction_entries(doc, stream)
        if receipts is not None:
            dated = self.receipts_reconcile(receipts["path"], frozen=receipts["frozen"],
                                            session_id=stream.session_id, requests_observed=len(stream.starts),
                                            killed=receipts["killed"])
            extra["date_summary"] = dated
            if self.account_compaction:
                extra["compaction_receipts"] = dated["compaction_receipts"]
                extra["compaction_accounting_complete"] = dated["compaction_receipts"] == len(compaction)
        # `tg.reconcile` derives these outcomes itself (from the client's error event and exit code)
        derived = outcome or next((f for f in ("client_inactivity", "context_overflow", "compaction_failed",
                                               tg.RUNAWAY_CANDIDATE) if f in stream.gate.flags), None)
        if getattr(stream, "runaway_candidate", None) is not None:
            extra["runaway_candidate"] = dict(stream.runaway_candidate)       # S30: the client evidence the chain promotes
        stream.terminal_shape = self._terminal_shape(doc, rc, derived)
        return aa.Reconciliation(
            outcome=derived,
            unmatched_export_messages=summary["unmatched_export_messages"], trailing=summary["trailing"],
            uncharged_trailing=summary["uncharged_trailing"], compaction=compaction, extra=extra)

    def _compaction_entries(self, doc, stream):
        entries, before = [], 0
        for message in doc.get("messages", []):
            if message.get("type") == "assistant":
                before += 1
            elif message.get("type") == "compaction":
                try:
                    values = tg.usage_tuple(message.get("tokens"))
                except tg.TransportAbort:
                    raise tg.TransportAbort("compaction usage missing or malformed: its tokens cannot be counted") \
                        from None
                output, reasoning, inp, read, write = values
                usage = Usage(input=inp, cache_read=read, cache_write=write, output=output, reasoning=reasoning)
                info = dict(reason=message.get("reason"), status=message.get("status"), usage=usage.as_dict())
                entries.append(info)
                stream.compaction_events.append((before, info))
        return entries

    def _terminal_shape(self, doc, rc, outcome):
        if outcome == "client_inactivity":
            return "client_cut"
        if outcome in ("compaction_failed", tg.RUNAWAY_CANDIDATE):
            return "error"
        if outcome in tg.KILL_OUTCOMES:
            return "cancel"
        if outcome == "context_overflow":
            return "error"
        assistants = [m for m in doc.get("messages", []) if m.get("type") == "assistant"]
        return "length" if assistants and assistants[-1].get("finish") == "length" else "stop"

    def receipts_reconcile(self, path, **kw):
        got = datefreeze.reconcile(path, allowed_kinds=self.receipt_kinds, **kw)
        if self.m64:
            got = dict(got, compaction_receipts=got["receipts"] - got["requests"])
        return got

    def request_classes(self, stream, transcript):
        """The worker requests of the session, from the FINALIZED export (opencode 2.0.20 emits no live event for a
        compaction request): one task request per assistant message (an interrupted trailing one included: its generation
        was admitted), and per compaction message its summary request(s) between the tasks it separates. A completed
        compaction is 1 request, or 2 when the first summary missed the template and the retry matched; a failed one is
        exactly 2 (the template twice, P370). The title agent is disabled in the carrier: no auxiliary requests."""
        out = []
        for message in transcript.doc.get("messages", []):
            kind = message.get("type")
            if kind == "assistant":
                out.append(dict(cls="task"))
            elif kind == "compaction":
                if not self.account_compaction:
                    raise tg.TransportAbort("the export holds a compaction request in a configuration without compaction")
                out.append(dict(cls="compaction", repeat=(2, 2) if message.get("status") == "failed" else (1, 2)))
        return out

    def bind_stream(self, stream, *, paths, attempt):
        if self.m64 and "toolwindows" in paths:
            stream.toolwindows = tw.Receipts(paths["toolwindows"], attempt.attempt_id)

    def tool_windows(self, stream, final=False):
        """`[(start, end_or_None, name)]` epoch seconds: the completed `tool_use` events, plus (M64, A4) every call the
        plugin saw start that no event has completed yet (open, or closed by its end receipt). Validated on every call:
        a corrupt receipt file, or a completed `tool_use` whose call id has no start receipt (the plugin did not run for
        it; a call the toolbounds plugin rejected before any window hook ran is the one exception), raises
        `ArmContractError`. `final`: the client is gone (a torn last receipt line is corruption)."""
        windows = list(stream.tool_windows)
        receipts = stream.toolwindows
        if receipts is None:
            return windows
        receipts.poll(stream.session_id, final=final)
        for call in sorted(stream.completed_calls):
            if call not in receipts.calls and call not in stream.unexecuted_calls:
                raise aa.ArmContractError(
                    f"tool_use {call!r} has no start receipt: the tool-window plugin did not run for it")
        extra = [(c["start_ms"] / 1000.0, None if c["end_ms"] is None else c["end_ms"] / 1000.0, c["tool"])
                 for call, c in receipts.calls.items() if call not in stream.completed_calls]
        return windows + sorted(extra, key=lambda w: (w[0], w[2]))

    def evidence_root(self, workdir):
        """tg1 keeps `opencode_transcripts`; the M64 arms use `transcripts/<arm>` (spec 9)."""
        return Path(workdir) / ("transcripts/" + self.arm_id if self.m64 else "opencode_transcripts")

    def row_identity_fields(self):
        return dict(bench="opencode", schema_version=3)

    def metrics(self, p, transcript, export):
        return dict(tool_bounds_rejections=tool_bounds_rejections(export),
                    loop_metrics=p.loop_metrics(p._metric_export(export)),
                    traffic=p.traffic_metrics(p._metric_export(export)))

    def identity_binary(self):
        exe = Path(os.environ.get("OPENCODE_PROBE_BIN") or self.p._default_opencode_bin())
        return (exe if exe.is_file() else Path(self.p.__file__)), exe.is_file()

    def identity_summary(self, ident, binary_exists):
        out = dict(opencode_version=ident["opencode_version"])
        if binary_exists:
            out["opencode_exe_sha256"] = ident["opencode_exe_sha256"]
        if self.tg2 and "gradle_user_home" in (ident.get("policy") or {}):     # S26 §3: tg2's `--print-identity` carries it
            out["gradle_user_home"] = ident["policy"]["gradle_user_home"]
        return out

    def merge_receipts(self, reconciliation, summary):
        reconciliation.extra["date_summary"] = summary
        if self.account_compaction:
            reconciliation.extra["compaction_receipts"] = summary["compaction_receipts"]
            reconciliation.extra["compaction_accounting_complete"] = (
                summary["compaction_receipts"] == reconciliation.compaction_count)

    def transport_cause(self, exc):
        """Incident classification belongs to the M64 chain policy (incident_retry) and the P426 one (p426_continue); plain
        tg1 aborts and restarts the load."""
        return exc.cause if (self.m64 or self.p426) and isinstance(exc, TransportFailure) else None

    def tmp_escapes(self, transcript, env):
        return pg.tmp_escapes(transcript.doc, env)
