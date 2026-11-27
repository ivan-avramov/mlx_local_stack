"""M62 passive request accounting. No model, process or grading dependencies."""

from __future__ import annotations
import json
import math
import re
import time
from .convergence import resolved_thinking_budget

POLICY = dict(
    no_progress_tokens=81920,
    no_progress_requests=40,
    identical_calls=8,
    output_tokens=327680,
    requests=150,
    thinking_budget=81920,
    max_tokens=102400,
)
# C147 §3: a cooperative runner cancel is reconciled exactly like a gate stop but is never a nonconv kind. S27 §4.5 (C373):
# `interrupt` is the deterministic interrupt positive's harness-issued stop (positives runs only; never a nonconv kind).
KILL_OUTCOMES = ("looping", "hard_ceiling", "stalled", "exec_timeout", "client_resource", "runner_cancel", "interrupt")
# S30 (C397): a model runaway inside a streamed tool call. The server ends the stream with `{"error": INCOMPLETE_TOOL_CALL}`
# once `max_tokens` is spent inside an unclosed tool call. The probe never decides the runaway: on the registered shape
# (`runaway_candidate_evidence`) it ends the item as RUNAWAY_CANDIDATE (never a scored kind); only the `p426_continue` chain
# promotes it to TOOL_CALL_RUNAWAY from the worker log. Every other consumer keeps the transport abort.
INCOMPLETE_TOOL_CALL = "Generation ended with an incomplete tool call."
RUNAWAY_CANDIDATE = "tool_call_runaway_candidate"
TOOL_CALL_RUNAWAY = "tool_call_runaway"
PRECEDENCE = (
    "looping",
    "hard_ceiling",
    "stalled",
    "exec_timeout",
    "client_resource",
    "context_overflow",
    "client_inactivity",
    "compaction_failed",
    RUNAWAY_CANDIDATE,
    "budget_hit",
)
# C154 (P280): pinned 2.0.20 `run` interrupts an execution after 60 min without a durable session event (hard-coded
# TTL); it then emits this part-less error and exits 1. Only the observed mid-stream shape is scored: the in-flight
# message exported as below with no usage. Other variants (interrupt inside a tool after the provider finished, with
# usage; error suppressed after an earlier error) are not this shape and still abort.
INACTIVITY_ERROR = {"type": "aborted", "message": "Session interrupted: inactivity"}
INACTIVITY_TRAILING_ERROR = {"type": "aborted", "message": "Step interrupted"}
# P370 / A2 (pinned 2.0.20, fixture `opencode_2.0.20_compaction_failed.json`): the model fails opencode's summary template
# twice. The client emits ONE part-less error event and exits 1; the export ends with the compaction message (`status:
# failed`, the same error, the tokens of BOTH summary requests) and a single `idle` message with `outcome: failed`; no
# assistant message follows. A scaffold OUTCOME (scored strict-fail), not transport corruption: registered only for an
# arm that runs compaction (`reconcile(..., compaction_failed=True)`).
COMPACTION_FAILED_ERROR = {"type": "compaction.failed", "message": "Compaction summary did not match the required template"}


class TransportAbort(RuntimeError):
    """Evidence or infrastructure cannot support a scored row."""


class GraderInfraError(TransportAbort):
    """S27 §5.1 (X6): a grader INFRASTRUCTURE fault of the closed list, raised only where the harness's own grader-path
    operation fails — `kind`: `spawn` (a container / its storage did not start), `transport` (docker daemon / CLI / socket
    loss), `image` (the pinned image is unavailable), `connection` (a grader-path connection loss). Never derived from text a
    grade embeds (agent output). A grader timeout, mem_kill, OOM or tamper result is the item's OUTCOME, never this."""
    KINDS = ("spawn", "transport", "image", "connection")

    def __init__(self, message, *, kind):
        if kind not in self.KINDS:
            raise ValueError(f"grader infrastructure kind {kind!r} is not on the closed list {self.KINDS}")
        super().__init__(message)
        self.kind = kind


class GraderInfraAbort(TransportAbort):
    """S27 §5.1 / §5.8: a grader infrastructure fault that ends the probe (`stage`: `generation` for an interim grade, `final_grade`
    once the in-probe regrades are exhausted). The abort stamp's cause is `grader_infra`."""

    def __init__(self, message, *, stage, faults=()):
        super().__init__(message)
        self.stage = stage
        self.faults = list(faults)


def grader_infra_fault(exc) -> bool:
    """True when `exc` is a grader infrastructure fault typed at its source (`GraderInfraError`, or the probe-ending
    `GraderInfraAbort`); the message text is never consulted (X6)."""
    return isinstance(exc, (GraderInfraError, GraderInfraAbort))


def usage_tuple(tokens):
    try:
        values = (
            tokens["output"],
            tokens["reasoning"],
            tokens["input"],
            tokens["cache"]["read"],
            tokens["cache"]["write"],
        )
    except (KeyError, TypeError):
        raise TransportAbort("missing request usage") from None
    if any(type(n) is not int or n < 0 for n in values):
        raise TransportAbort("usage must contain non-negative integers, not bools")
    return values


class TokenTurnGate:
    def __init__(
        self, baseline_failing, *, context_limit=262144, universe_size=None, policy=None
    ):
        self.policy = dict(POLICY if policy is None else policy)
        self.context_limit = context_limit
        self.baseline = self.best = baseline_failing
        self.universe_size = universe_size
        self.last_progress_boundary = 0
        self.request_usage = []
        self.usage = {}
        self.pending = set()
        self.stall_wait = None
        self.flags = set()
        self.stop_reason = None
        self.trajectory = []
        self.previous_tool = None
        self.identical_run = self.max_identical_run_live = 0
        self.first_crossing_request = None
        self.output_at_crossing = None
        self.decision_backlog_max = 0
        self.inflight_s_at_stop = None
        self.requests_at_kill = None

    @property
    def no_progress_tokens(self):
        return sum(r[1] for r in self.request_usage[self.last_progress_boundary :])

    @property
    def no_progress_requests(self):
        return len(self.request_usage) - self.last_progress_boundary

    @property
    def output_tokens(self):
        return sum(r[1] for r in self.request_usage)

    @property
    def primary(self):
        return next((k for k in PRECEDENCE if k in self.flags), None)

    def tool(self, name, inputs):
        sig = (name, json.dumps(inputs, sort_keys=True, allow_nan=False))
        return self.on_tool_call(sig)

    def on_tool_call(self, sig):
        self.identical_run = self.identical_run + 1 if sig == self.previous_tool else 1
        self.previous_tool = sig
        self.max_identical_run_live = max(
            self.max_identical_run_live, self.identical_run
        )
        return self.check(tool_request=len(self.request_usage) + 1)

    def complete(self, message_id, tokens, *, check=True):
        if (
            not isinstance(message_id, str)
            or not message_id
            or message_id in self.usage
        ):
            raise TransportAbort("missing or duplicate message id")
        values = usage_tuple(tokens)
        visible, reasoning, *inputs = values
        output = visible + reasoning
        prompt = sum(inputs)
        budget = resolved_thinking_budget(
            dict(thinking_budget=81920, prompt_tokens=prompt),
            context_limit=self.context_limit,
            max_tokens=102400,
        )
        if budget is None:
            raise TransportAbort("cannot resolve completed request budget")
        self.usage[message_id] = values
        self.on_request(len(self.request_usage) + 1, output, prompt, budget)
        self.request_usage[-1] = (message_id, output, prompt, budget)
        return self.check() if check else None

    def on_request(self, j, output_j, prompt_j, b_j):
        if j != len(self.request_usage) + 1:
            raise TransportAbort("non-sequential completed request")
        self.request_usage.append((str(j), output_j, prompt_j, b_j))
        if output_j >= b_j:
            self.flags.add("budget_hit")

    def on_capture(self, boundary):
        self.pending.add(boundary)

    def on_grade(self, boundary, failing, gradeable, tampered):
        return self.grade(boundary, failing if gradeable else None, tampered)

    def decision(self):
        return self.check()

    def terminal(self, final_request, final_grade):
        if final_request is not None:
            self.on_request(*final_request)
        if final_grade is not None:
            self.on_grade(*final_grade)
        return self.decision()

    def grade(self, boundary, failing, tampered=False):
        self.pending.discard(boundary)
        self.trajectory.append((boundary, failing, tampered))
        if failing is not None and not tampered and failing < self.best:
            self.best = failing
            self.last_progress_boundary = max(self.last_progress_boundary, boundary)
        return self.check()

    def stop(self, reason):
        self.flags.add(reason)
        if self.stop_reason is None:
            self.stop_reason = reason
        return self.stop_reason

    def check(self, *, tool_request=None):
        p = self.policy
        conditions = []
        if self.max_identical_run_live >= p["identical_calls"]:
            conditions.append("looping")
        if (
            self.output_tokens >= p["output_tokens"]
            or len(self.request_usage) >= p["requests"]
        ):
            conditions.append("hard_ceiling")
        stalled = (
            self.no_progress_tokens >= p["no_progress_tokens"]
            or self.no_progress_requests >= p["no_progress_requests"]
        )
        if conditions or stalled:
            if self.first_crossing_request is None:
                self.first_crossing_request = tool_request or len(self.request_usage)
                self.output_at_crossing = self.output_tokens
            self.decision_backlog_max = max(
                self.decision_backlog_max,
                len(self.request_usage) - self.first_crossing_request,
            )
        if not stalled:
            self.stall_wait = None
        else:
            if self.stall_wait is None:
                # Freeze the capture cohort at the crossing. Later edits cannot extend it.
                self.stall_wait = {b for b in self.pending if b > self.last_progress_boundary}
            self.stall_wait &= {b for b in self.pending if b > self.last_progress_boundary}
            if not self.stall_wait:
                conditions.append("stalled")
        self.flags.update(conditions)
        if conditions:
            self.stop(conditions[0])
        return self.stop_reason

    def report(self):
        first = self.first_crossing_request
        return dict(
            stop_reason=self.stop_reason,
            first_crossing_request=first,
            requests_completed=len(self.request_usage),
            output_tokens_completed=self.output_tokens,
            requests_completed_at_kill=self.requests_at_kill,
            no_progress_tokens=self.no_progress_tokens,
            no_progress_requests=self.no_progress_requests,
            max_identical_run_live=self.max_identical_run_live,
            universe_size=self.universe_size,
            baseline_failing=self.baseline,
            best_failing=self.best,
            failing_trajectory=self.trajectory,
            decision_backlog_max=self.decision_backlog_max,
            post_threshold_tokens_known=(
                self.output_tokens - self.output_at_crossing if first else 0
            ),
            inflight_s_at_stop=self.inflight_s_at_stop,
            inflight_tokens="unknown",
        )


def tool_completion_input(state):
    """Validate opencode 2.0.20 CLI MiniToolPart's terminal state projection."""
    try:
        if not isinstance(state, dict) or state["status"] not in ("completed", "error"):
            raise ValueError()
        if not isinstance(state["input"], dict) or not isinstance(state["metadata"], dict):
            raise ValueError()
        clock = state["time"]
        if not isinstance(clock, dict) or any(
            type(clock[k]) not in (int, float) or not math.isfinite(clock[k])
            for k in ("start", "end")
        ):
            raise ValueError()
        fields = ("output", "title") if state["status"] == "completed" else ("error",)
        if any(not isinstance(state[k], str) for k in fields):
            raise ValueError()
        return state["input"]
    except (KeyError, TypeError, ValueError):
        raise TransportAbort("malformed tool completion state") from None


class EventStream:
    """Incremental bytes parser. Consumers must serialize accept/grade on their gate."""

    def __init__(self, gate, on_complete=None):
        self.gate = gate
        self.on_complete = on_complete
        self.buffer = b""
        self.seen = set()
        self.session_id = None
        self.active = None
        self.started_at = None
        self.starts = []
        self.errors = []
        self.error_offsets = []        # byte offset in the events file of each entry in `errors` (None: not fed)
        self.offset = 0                # file offset of the first byte of `buffer`
        self.current_offset = None     # file offset of the line being accepted
        self.signal_offset = None      # events-file size when the probe signalled the client; None = never
        self.step_end_offsets = []     # S27 §4.1: the events-file END offset of each accepted step_finish line, in order
        self.step_start_offsets = []   # S27 X2: the events-file END offset of each accepted step_start line, in order
        self.base_url = None           # this run's provider base URL (the one registered message suffix)
        # (request index, part id, tool name, shell command text) in live completion order (C147 linkage).
        self.tool_events = []
        self.last_event = time.monotonic()
        self.event_types_seen = {}
        self.torn_tail = False
        # S30: part id -> (message id, tool, input, gate tool state before the charge, tool_events length, gate tool state
        # after the charge) of every errored tool part, so that the registered runaway shape's never-executed part can be
        # un-charged at reconcile
        self.errored_tools = {}
        self.runaway_candidate = None   # S30: the client evidence of the registered shape (set by `reconcile`)

    def feed(self, data):
        self.buffer += data
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            self.current_offset = self.offset
            self.offset += len(line) + 1
            try:
                value = json.loads(
                    line.decode("utf-8"),
                    parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)),
                )
            except (ValueError, UnicodeError) as exc:
                raise TransportAbort("malformed complete event line") from exc
            self.accept(value)

    def finish(self, *, killed=False):
        if self.buffer:
            if not killed:
                raise TransportAbort("partial event at terminal drain")
            self.torn_tail = True
            self.buffer = b""

    def accept(self, e):
        index = self.current_offset
        if not isinstance(e, dict):
            raise TransportAbort("event is not an object")
        kind = e.get("type")
        if not isinstance(kind, str) or not kind:
            raise TransportAbort("missing event type")
        self.event_types_seen[kind] = self.event_types_seen.get(kind, 0) + 1
        self.last_event = time.monotonic()
        if kind not in ("step_start", "step_finish", "tool_use", "error"):
            return
        session = e.get("sessionID")
        if (
            not isinstance(session, str)
            or not session
            or (self.session_id and session != self.session_id)
        ):
            raise TransportAbort("missing/mismatched session id")
        self.session_id = session
        part = e.get("part")
        if kind == "error":
            if not isinstance(e.get("error"), dict) or not isinstance(e["error"].get("type"), str):
                raise TransportAbort("malformed error event")
            # Native error events have no part. Their projection is validated above.
            if part is None:
                self.errors.append(e["error"])
                self.error_offsets.append(index)
                return
        if not isinstance(part, dict) or not isinstance(part.get("id"), str) or not part["id"]:
            raise TransportAbort("missing event part id")
        key = (kind, part["id"])
        if key in self.seen:
            raise TransportAbort("duplicate event")
        self.seen.add(key)
        if kind == "error":
            self.errors.append(e["error"])
            self.error_offsets.append(index)
            return
        mid = part.get("messageID")
        if not isinstance(mid, str) or not mid:
            raise TransportAbort("missing message id")
        if kind == "step_start":
            if self.active is not None:
                raise TransportAbort("second step_start: retry")
            if mid in self.starts:
                raise TransportAbort("reused message id")
            self.active = mid
            self.starts.append(mid)
            self.step_start_offsets.append(self.offset if self.current_offset is not None else None)
            self.started_at = time.monotonic()
            return
        if mid != self.active:
            raise TransportAbort("event message id mismatch")
        if kind == "tool_use":
            try:
                if not isinstance(part["tool"], str) or not part["tool"]:
                    raise TransportAbort("malformed tool name")
                inputs = tool_completion_input(part["state"])
                command = inputs.get("command")
                if part["state"]["status"] == "error":
                    self.errored_tools[part["id"]] = (mid, part["tool"], inputs, _gate_tool_state(self.gate),
                                                      len(self.tool_events))
                self.tool_events.append((len(self.gate.request_usage) + 1, part["id"], part["tool"],
                                         command if isinstance(command, str) else ""))
                self.gate.tool(part["tool"], inputs)
                if part["id"] in self.errored_tools:      # S30: the state the charge left (what un-charging takes back)
                    self.errored_tools[part["id"]] += (_gate_tool_state(self.gate),)
            except (KeyError, TypeError, ValueError):
                raise TransportAbort("malformed tool completion") from None
        if kind == "step_finish":
            usage_tuple(part.get("tokens"))
            self.gate.complete(mid, part.get("tokens"), check=False)
            self.step_end_offsets.append(self.offset if self.current_offset is not None else None)
            if self.on_complete:
                self.on_complete(len(self.gate.request_usage))
            self.gate.check()
            self.active = None
            self.started_at = None


def context_overflow(error):
    return (
        isinstance(error, dict)
        and error.get("type") == "provider.invalid-request"
        and error.get("status") == 400
        and bool(
            re.search(
                r"maximum context length is \d+ tokens.*messages resulted in \d+ tokens",
                json.dumps(error),
                re.I | re.S,
            )
        )
    )


# Frozen shapes of what the pinned 2.0.20 client reports when the PROBE signals it (SIGTERM) mid-request.
# A: the aborted fetch, exactly ABORT_FETCH; B: a retry against the already-exiting local server, exactly
# ABORT_UNABLE, optionally followed by ` (<this run's base URL>)` (the form the client uses when it names the URL;
# not seen on the pinned 2.0.20 runs so far, pinned defensively).
ABORT_FETCH = ("Transport: The socket connection was closed unexpectedly. "
               "For more information, pass `verbose: true` in the second argument to fetch()")
ABORT_UNABLE = "Transport: Unable to connect. Is the computer able to access the url?"


def uncharged_trailing(message):
    """C154 evidence for an interrupted message whose usage never reached the client: persisted size and seconds.
    Fails closed: the evidence must be auditable."""
    content = message.get("content")
    t = message.get("time")
    if not isinstance(content, list) or not isinstance(t, dict):
        raise TransportAbort("interrupted assistant evidence malformed")
    chars = dict(reasoning=0, text=0)
    for c in content:
        if isinstance(c, dict) and c.get("type") in chars:
            if not isinstance(c.get("text"), str):
                raise TransportAbort("interrupted assistant evidence malformed")
            chars[c["type"]] += len(c["text"])
    created, streamed = t.get("created"), t.get("streamed")
    if any(type(v) is not int for v in (created, streamed)) or streamed < created:
        raise TransportAbort("interrupted assistant evidence malformed")
    try:
        streamed_s = (streamed - created) / 1000
    except OverflowError:
        raise TransportAbort("interrupted assistant evidence malformed") from None
    return dict(reasoning_chars=chars["reasoning"], text_chars=chars["text"], streamed_s=streamed_s)


def own_abort_shape(error, base_url=None):
    """"fetch" | "unable" for the two registered post-signal transport errors (complete messages), else None."""
    if not (isinstance(error, dict) and error.get("type") == "unknown" and isinstance(error.get("message"), str)):
        return None
    message = error["message"]
    if message == ABORT_FETCH:
        return "fetch"
    if message == ABORT_UNABLE or (base_url and message == f"{ABORT_UNABLE} ({base_url})"):
        return "unable"
    return None


def tolerated_abort_errors(stream):
    """Indices into stream.errors that are our own signal's aftermath: at most one of each registered shape, and
    only for bytes written at or after the events-file size the probe recorded when it signalled the client
    (raw file position, so bytes written earlier but ingested later are still pre-signal)."""
    if stream.signal_offset is None:
        return set()
    seen, tolerated = set(), set()
    for position, (error, offset) in enumerate(zip(stream.errors, stream.error_offsets)):
        shape = own_abort_shape(error, stream.base_url)
        if shape and shape not in seen and offset is not None and offset >= stream.signal_offset:
            seen.add(shape)
            tolerated.add(position)
    return tolerated


def failed_compaction_export(export):
    """Does the export end exactly as a failed compaction does (the last compaction message failed with the registered
    error, and only the `idle` / `failed` marker follows it)?"""
    try:
        messages = export["messages"]
        at = [i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("type") == "compaction"]
    except (KeyError, TypeError):
        return False
    if not at:
        return False
    last, tail = messages[at[-1]], messages[at[-1] + 1:]
    return (last.get("status") == "failed" and last.get("error") == COMPACTION_FAILED_ERROR and len(tail) == 1
            and isinstance(tail[0], dict) and tail[0].get("type") == "idle" and tail[0].get("outcome") == "failed")


_GATE_TOOL_FIELDS = ("previous_tool", "identical_run", "max_identical_run_live", "stop_reason", "first_crossing_request",
                     "output_at_crossing", "decision_backlog_max")


def _gate_inputs(gate):
    """What the gate's `check` reads besides the tool fields: a later event that changed any of it re-derives the verdict."""
    return (len(gate.request_usage), frozenset(gate.pending), len(gate.trajectory), gate.best, gate.last_progress_boundary)


def _gate_tool_state(gate):
    """What `TokenTurnGate.tool` (and the check it runs) can change, copied; plus the check's other inputs at that moment."""
    state = {k: getattr(gate, k) for k in _GATE_TOOL_FIELDS}
    state.update(flags=set(gate.flags), stall_wait=None if gate.stall_wait is None else set(gate.stall_wait),
                 inputs=_gate_inputs(gate))
    return state


def registered_runaway_error(error):
    """S30: the ONE error event of the registered shape: `provider.invalid-output`, status 200, response exactly
    `{"body": <JSON {"error": INCOMPLETE_TOOL_CALL}>}`, a string message, no other key."""
    if not (isinstance(error, dict) and set(error) == {"type", "message", "status", "response"}):
        return False
    if error["type"] != "provider.invalid-output" or type(error["status"]) is not int or error["status"] != 200:
        return False
    response = error["response"]
    if not isinstance(error["message"], str) or not (isinstance(response, dict) and set(response) == {"body"}
                                                     and isinstance(response["body"], str)):
        return False
    try:
        body = json.loads(response["body"], parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except ValueError:
        return False
    return body == {"error": INCOMPLETE_TOOL_CALL}


def runaway_candidate_evidence(stream, export, rc, outcome):
    """S30 Definitions, the registered shape (pinned 2.0.20): no kill and no own signal, exit 1, exactly ONE error event
    (`registered_runaway_error`), the in-flight message without a step_finish whose LAST tool event is its one errored tool
    part with an empty input, and in the export that message last, `finish` error, the same error, no usage, its last TOOL part
    that tool part (status error, input `{}`, the same error) — non-tool parts (reasoning, the raw text) may follow it. -> the client evidence | None (anything else)."""
    if outcome is not None or rc != 1 or stream.signal_offset is not None or len(stream.errors) != 1:
        return None
    error = stream.errors[0]
    if not registered_runaway_error(error):
        return None
    active = stream.active
    if not isinstance(active, str) or active in stream.gate.usage or not stream.tool_events:
        return None
    part_id = stream.tool_events[-1][1]
    errored = stream.errored_tools.get(part_id)
    if errored is None or errored[0] != active or errored[2] != {} or errored[4] != len(stream.tool_events) - 1:
        return None
    if [p for p, e in stream.errored_tools.items() if e[0] == active] != [part_id]:
        return None
    try:
        assistants = [m for m in export["messages"] if isinstance(m, dict) and m.get("type") == "assistant"]
    except (KeyError, TypeError):
        return None
    last = assistants[-1] if assistants else None
    if not (isinstance(last, dict) and last.get("id") == active and last.get("finish") == "error" and last.get("error") == error
            and last.get("tokens") is None and isinstance(last.get("content"), list) and last["content"]):
        return None
    tools = [c for c in last["content"] if isinstance(c, dict) and c.get("type") == "tool"]
    failed = [c for c in tools if isinstance(c.get("state"), dict) and c["state"].get("status") == "error"]
    part = tools[-1] if tools else None        # S30 R4: the engine may append the raw `<tool_call>` text part after it
    if part is None or len(failed) != 1 or failed[0] is not part or part.get("id") != part_id:
        return None
    if part["state"].get("input") != {} or part["state"].get("error") != error:
        return None
    return dict(message_id=active, tool_part_id=part_id, tool=errored[1], error=dict(error), rc=rc,
                requests_started=len(stream.starts))


def _uncharge_tool(stream, part_id):
    """S30: the registered shape's errored, never-executed tool part is not the gate's tool / loop accounting: the gate's tool
    state before its charge is restored whole (every field the charge can change: the tool / loop fields, crossing and stall
    metadata, the flags it added, the stop reason) and its `tool_events` entry dropped (it is the stream's last tool event).
    What a later event changed stays (a flag the charge did not add, e.g. a watchdog `exec_timeout`); when a later event
    changed a restored field or the check's other inputs (a grade, a capture), the restored state is re-checked so that the
    verdict is what those events alone support."""
    _mid, _tool, _inputs, pre, index, post = stream.errored_tools[part_id]
    gate = stream.gate
    later = _gate_inputs(gate) != post["inputs"]
    for key in _GATE_TOOL_FIELDS:
        if getattr(gate, key) == post[key]:
            setattr(gate, key, pre[key])
        else:
            later = True
    if gate.stall_wait == post["stall_wait"]:
        gate.stall_wait = None if pre["stall_wait"] is None else set(pre["stall_wait"])
    else:
        later = True
    gate.flags -= post["flags"] - pre["flags"]
    if later:
        gate.check()
    del stream.tool_events[index:]


def reconcile(stream, export, rc, outcome=None, *, compaction_failed=False, runaway_candidate=False):
    """Match native IDs before normalization, then charge permitted missing completions. `compaction_failed`: the
    configuration runs compaction, so the registered failed-compaction shape is a scored outcome instead of an abort.
    `runaway_candidate` (S30: a `p426_continue` probe only): the registered tool-call runaway shape ends the item as the
    RUNAWAY_CANDIDATE outcome (its client evidence in `stream.runaway_candidate`) instead of the transport abort."""
    stream.finish(killed=outcome in KILL_OUTCOMES or outcome == "client_exit_hang")
    gate = stream.gate
    exit_hang = outcome == "client_exit_hang"
    if exit_hang:
        outcome = None
        rc = 0
    if stream.errors and outcome in KILL_OUTCOMES:
        # C147: SIGTERM makes the client abort its in-flight fetch and report a transport error while it persists
        # the aborted assistant message. Only for our own stops, only after the signal, one per registered shape.
        tolerated = tolerated_abort_errors(stream)
        stream.errors = [e for n, e in enumerate(stream.errors) if n not in tolerated]
    if stream.errors:
        if rc == 1 and len(stream.errors) == 1 and context_overflow(stream.errors[0]):
            outcome = "context_overflow"
        elif rc == 1 and len(stream.errors) == 1 and outcome is None and stream.errors[0] == INACTIVITY_ERROR:
            outcome = "client_inactivity"
        elif (compaction_failed and rc == 1 and len(stream.errors) == 1 and outcome is None
              and stream.errors[0] == COMPACTION_FAILED_ERROR and failed_compaction_export(export)):
            outcome = "compaction_failed"
        elif runaway_candidate and runaway_candidate_evidence(stream, export, rc, outcome) is not None:
            stream.runaway_candidate = runaway_candidate_evidence(stream, export, rc, outcome)
            _uncharge_tool(stream, stream.runaway_candidate["tool_part_id"])
            outcome = RUNAWAY_CANDIDATE
        else:
            raise TransportAbort("error event / Step.Failed")
    killed = outcome in KILL_OUTCOMES
    if outcome is not None and not killed and outcome not in ("context_overflow", "client_inactivity",
                                                              "compaction_failed", RUNAWAY_CANDIDATE):
        raise TransportAbort("unknown terminal outcome")
    if outcome == RUNAWAY_CANDIDATE and stream.runaway_candidate is None:
        raise TransportAbort("unknown terminal outcome")          # S30: a candidate only from the registered shape
    if not killed and not outcome and rc != 0:
        raise TransportAbort("unexpected exit")
    if outcome:
        gate.flags.add(outcome)
    try:
        messages = [m for m in export["messages"] if m.get("type") == "assistant"]
    except (KeyError, TypeError, AttributeError):
        raise TransportAbort("bad export") from None
    seen = set()
    extras = []
    unmatched = []
    charged = set()
    for i, m in enumerate(messages):
        mid = m.get("id")
        if not isinstance(mid, str) or not mid or mid in seen:
            raise TransportAbort("export message id missing/duplicate")
        seen.add(mid)
        if m.get("retry"):
            raise TransportAbort("export retry")
        error = m.get("error")
        if mid in gate.usage:
            if error or usage_tuple(m.get("tokens")) != gate.usage[mid]:
                raise TransportAbort("export usage/error mismatch")
            continue
        if error:
            if not isinstance(error, dict):
                raise TransportAbort("malformed assistant error")
            allowed = i == len(messages) - 1 and (
                (killed and error.get("type") == "aborted")
                or (outcome == "context_overflow" and context_overflow(error))
                or (outcome == "client_inactivity" and error == INACTIVITY_TRAILING_ERROR
                    and m.get("finish") == "error" and mid == stream.active)
                or (outcome == RUNAWAY_CANDIDATE and error == stream.runaway_candidate["error"]
                    and m.get("finish") == "error" and mid == stream.active)
            )
            if not allowed:
                raise TransportAbort("unexpected assistant error")
            if m.get("tokens") is not None:
                if not (killed and error.get("type") == "aborted"):
                    raise TransportAbort("interrupted/rejected assistant carries usage")
                # C147: our own stop landed inside a tool call after the step's stream finished: the usage is
                # real. Charged exactly like a completed-but-unpublished message (usage_tuple validates it).
                usage_tuple(m.get("tokens"))
                extras.append(m)
                charged.add(mid)
            unmatched.append(m)
            continue
        if not m.get("finish"):
            raise TransportAbort("unpublished assistant has no finish")
        extras.append(m)
        unmatched.append(m)
        if not killed and (outcome or i != len(messages) - 1 or mid != stream.active):
            raise TransportAbort("unmatched export assistant")
    if not set(gate.usage) <= seen:
        raise TransportAbort("live message missing in export")
    if not messages:
        raise TransportAbort("empty assistant export")
    if not killed and not outcome and messages[-1].get("finish") not in ("stop", "length", "content-filter"):
        raise TransportAbort("client silent, worker idle: session not finished")
    if not killed and not outcome and len(extras) > 1:
        raise TransportAbort("multiple unmatched assistants")
    if not killed and not outcome and stream.active and stream.active not in seen:
        raise TransportAbort("unfinished live message absent from export")
    if killed and stream.active and messages[-1]["id"] != stream.active:
        raise TransportAbort("active live message does not reconcile to trailing assistant")
    if outcome == "client_inactivity" and not (unmatched and unmatched[-1] is messages[-1] and messages[-1].get("error")):
        raise TransportAbort("inactivity interrupt without its interrupted trailing assistant")
    trailing = "none"
    if unmatched and unmatched[-1] is messages[-1]:
        trailing = (
            "interrupted_charged" if messages[-1]["id"] in charged
            else "interrupted" if messages[-1].get("error")
            else "unpublished" if killed else "final"
        )
    for m in extras:
        gate.complete(m["id"], m.get("tokens"))
    gate.check()
    return dict(primary=gate.primary, unmatched_export_messages=len(unmatched), trailing=trailing,
                uncharged_trailing=uncharged_trailing(messages[-1]) if outcome == "client_inactivity" else None)
