"""S30 / C397 — the probe side (spec 'The registered shape', 'Candidate, then promotion', 'Every pipeline step', criteria 1, 3, 6).

Through `bench.token_turn_gate.reconcile` over the real (minimised, scrubbed) `rust/react` events + export, and
`bench.arm_opencode.classify_error`. Class of each test in the comment above it:
  (a) reproduces a failure the specification fixes, (b) preserves an invariant (passes on the baseline and must keep passing),
  (c) new behaviour.
"""
from __future__ import annotations

import copy

import pytest

from bench import arm_opencode as ao
from bench import token_turn_gate as tg
from bench.tests.s30c_frozen import support as S


# ------------------------------------------------------------------------------------------------ the registered shape
# (a) the failure: the probe's own classifier aborted the leg on the registered shape (`TransportAbort("error event /
# Step.Failed")`); it must end the item with a candidate instead.
def test_the_registered_shape_ends_the_item_with_a_candidate_not_a_transport_abort():
    stream, result, error = S.real_replay()
    assert error is None, f"the registered shape aborted: {error}"
    assert result is not None


# (c) the candidate is a typed outcome, never one of the scored outcomes (spec: 'distinct from every scored outcome and from
# every transport abort'); the probe never decides `tool_call_runaway` itself.
def test_the_candidate_is_not_a_scored_outcome_and_not_yet_the_promoted_kind():
    stream, result, error = S.real_replay()
    assert error is None
    scored = (set(tg.PRECEDENCE) - {S.CANDIDATE}) | set(tg.KILL_OUTCOMES) | {"context_overflow", "client_inactivity",
                                                                              "compaction_failed"}
    assert stream.gate.primary not in scored
    assert not (scored & set(stream.gate.flags)), f"the candidate raised a scored flag: {stream.gate.flags}"
    assert stream.gate.primary != S.KIND
    assert S.KIND not in stream.gate.flags, "only the chain, from the server's record, may decide tool_call_runaway"


# (b/c) criterion 6 at the probe: a consumer that does not pass `runaway_candidate=True` (every non-p426 arm) keeps today's
# transport abort for the very same events.
def test_a_consumer_without_the_p426_flag_keeps_the_transport_abort():
    stream, result, error = S.real_replay(runaway_candidate=False)
    assert isinstance(error, tg.TransportAbort) and "error event" in str(error)
    assert S.CANDIDATE not in stream.gate.flags


# (c) the candidate names itself: the candidate kind is the gate's primary outcome and a flag.
def test_the_candidate_result_is_marked_as_a_runaway_candidate():
    stream, result, error = S.real_replay()
    assert error is None
    assert S.candidate_marker(stream, result), "nothing in the result / gate marks the candidate"


# (a) pipeline step: export reconciliation. The failed live message has no usage; it is neither a missing nor an unexpected
# message for this outcome; and the earlier live message is still matched to its usage.
def test_export_reconciliation_accepts_the_failed_live_message_without_usage():
    stream, result, error = S.real_replay()
    assert error is None
    assert stream.active is not None and stream.active in {m["id"] for m in S.real_export()["messages"]}
    assert len(stream.gate.usage) == 1, "the in-flight message must not be charged usage it never reported"


# (a) pipeline step: the errored, never-executed tool part is not charged to the gate's tool / loop accounting. Seven
# earlier identical `write {}` calls + the errored `write {}` would be an eighth identical call (policy `identical_calls`=8)
# and flag `looping`, which would outrank the runaway.
def test_the_errored_never_executed_tool_part_is_not_charged_to_loop_accounting():
    events = S.real_events()
    steps, live = [], []
    for n in range(7):
        step, mid, tokens = S.completed_write_step(n)
        steps += step
        live.append((mid, tokens))
    final = events[3:]                                   # the runaway step: start, text, errored write {}, error event
    export = S.export_with_live_steps(live)
    stream, result, error = S.replay(steps + final, export)
    assert stream.gate.max_identical_run_live == 7, "the errored tool part was charged as an eighth identical call"
    assert "looping" not in stream.gate.flags
    assert error is None, f"aborted: {error}"
    assert not any(part_id == "5d0076e7-b5e7-4faa-b200-add778be357c" for _, part_id, _, _ in stream.tool_events)


# (b) the errored part is not charged even when it is the ONLY tool-related event after the live steps: the loop counter
# is exactly what the completed calls made it.
def test_a_runaway_step_adds_no_tool_call_to_the_gate():
    stream, result, error = S.real_replay()
    assert error is None
    assert stream.gate.max_identical_run_live == 1       # only the completed `read` of the first step
    assert [t[2] for t in stream.tool_events] == ["read"]


# ------------------------------------------------------------------------------------------------ not the registered shape
def _aborts(events=None, export=None, **kw):
    stream, result, error = S.replay(events, export, **kw)
    return error


# (b) any deviation keeps today's abort. Baseline: every row passes (today everything with an error event aborts), so these
# guard the NEW code against over-accepting.
@pytest.mark.parametrize("name, changes", [
    ("other body", dict(response=dict(body='{"error": "Generation failed."}'))),
    ("body with extra field", dict(response=dict(body='{"error": "Generation ended with an incomplete tool call.", "x": 1}'))),
    ("body is a prefix of the registered one", dict(response=dict(body='{"error": "Generation ended with an incomplete tool call"}'))),
    ("non-200 status", dict(status=500)),
    ("status missing", dict(status=None)),
    ("another type", dict(type="provider.invalid-request")),
    ("transport type", dict(type="provider.transport")),
    ("unknown type with the registered body", dict(type="unknown")),
])
def test_a_deviating_error_event_keeps_todays_transport_abort(name, changes):
    events = S.mutate_error(S.real_events(), **changes)
    if changes.get("status", 0) is None:
        events[-1]["error"].pop("status")
    export = S.final_assistant_error(S.real_export(), events[-1]["error"])
    error = _aborts(events, export)
    assert isinstance(error, tg.TransportAbort), f"{name}: accepted as a candidate"
    assert "error event" in str(error)


@pytest.mark.parametrize("rc", [0, 2, 137, -15])
def test_another_exit_code_keeps_todays_behaviour(rc):
    stream, result, error = S.real_replay(rc=rc)
    assert isinstance(error, tg.TransportAbort), f"exit {rc} accepted as the registered shape"


# (b) a second error event (any kind) is not the registered shape: exactly ONE error event.
@pytest.mark.parametrize("second", [
    tg.INACTIVITY_ERROR,
    dict(type="provider.invalid-output", message="Invalid mlx-local/openai-compatible-chat stream event", status=200,
         response=dict(body=S.BODY)),
    dict(type="unknown", message="boom"),
])
def test_a_second_error_event_is_not_the_registered_shape(second):
    events = S.real_events()
    extra = {"type": "error", "timestamp": events[-1]["timestamp"] + 1, "sessionID": events[-1]["sessionID"],
             "error": copy.deepcopy(second)}
    error = _aborts(events + [extra])
    assert isinstance(error, tg.TransportAbort)


# (b) a step_finish for the in-flight message means the step reported usage: not the registered shape.
def test_a_step_finish_for_the_failed_message_is_not_the_registered_shape():
    events = S.real_events()
    finish = copy.deepcopy(events[2])
    finish["part"].update(id="prt_extra_finish", messageID=events[3]["part"]["messageID"])
    stream, result, error = S.replay(events[:-1] + [finish] + events[-1:])
    assert isinstance(error, tg.TransportAbort)


# (b) the tool part must be the errored, never-executed one with an empty input; a part that completed or carries an input
# is another shape.
@pytest.mark.parametrize("mutation", ["completed_state", "non_empty_input"])
def test_a_tool_part_that_is_not_errored_and_empty_is_not_the_registered_shape(mutation):
    events = S.real_events()
    use = events[-2]["part"]["state"]
    if mutation == "completed_state":
        use.update(status="completed", output="ok", title="write")
        use.pop("error", None)
    else:
        use["input"] = {"filePath": "src/lib.rs"}
    stream, result, error = S.replay(events)
    assert isinstance(error, tg.TransportAbort)


# (b) the export must show the same failed in-flight message: a final message that finished with usage and no error is
# another story (today: 'unexpected assistant error' / mismatch), not the candidate.
def test_an_export_whose_final_message_has_no_error_is_not_the_registered_shape():
    export = S.real_export()
    last = next(m for m in export["messages"] if m.get("finish") == "error")
    last.pop("error"), last.update(finish="stop")
    stream, result, error = S.replay(S.real_events(), export)
    assert isinstance(error, tg.TransportAbort)


# ------------------------------------------------------------------------------------------------ precedence and neighbours
# (b) an earlier kill outcome keeps precedence exactly as today: the harness-issued stop is the item's outcome and the
# unsignalled error event is not tolerated (today: abort). The candidate never overrides a kill.
@pytest.mark.parametrize("kill", list(tg.KILL_OUTCOMES))
def test_a_kill_outcome_keeps_precedence_over_the_candidate(kill):
    before = S.replay(S.real_events(), S.real_export(), outcome=kill, rc=1)[2]
    stream, result, error = S.real_replay(outcome=kill)
    assert type(error) is type(before) and str(error) == str(before), "a kill outcome's handling changed"
    assert S.KIND not in stream.gate.flags


# (b) a kill the gate already decided from the live stream (looping) outranks the candidate: if the item is accepted at all,
# its primary outcome stays `looping`, never the runaway.
def test_a_gate_decided_looping_stays_the_primary_outcome():
    steps, live = [], []
    for n in range(8):
        step, mid, tokens = S.completed_write_step(n)
        steps += step
        live.append((mid, tokens))
    stream, result, error = S.replay(steps + S.real_events()[3:], S.export_with_live_steps(live))
    assert "looping" in stream.gate.flags
    assert stream.gate.primary == "looping"
    assert S.KIND not in stream.gate.flags


# (b) context_overflow, client_inactivity and compaction_failed are derived exactly as before.
def test_context_overflow_is_unchanged():
    err = dict(type="provider.invalid-request", status=400, message="x",
               response=dict(body="maximum context length is 262144 tokens. However, your messages resulted in 270000 tokens"))
    events = S.real_events()[:4]
    events.append({"type": "error", "timestamp": 1, "sessionID": events[0]["sessionID"], "error": err})
    export = S.final_assistant_error(S.real_export(), err)
    for m in export["messages"]:
        if m.get("finish") == "error":
            m["content"] = []
    stream, result, error = S.replay(events, export)
    assert error is None and "context_overflow" in stream.gate.flags and S.KIND not in stream.gate.flags


def test_a_part_less_inactivity_error_is_still_client_inactivity():
    events = S.real_events()[:4]
    events.append({"type": "error", "timestamp": 1, "sessionID": events[0]["sessionID"], "error": tg.INACTIVITY_ERROR})
    export = S.real_export()
    for m in export["messages"]:
        if m.get("finish") == "error":
            m["error"], m["content"] = copy.deepcopy(tg.INACTIVITY_TRAILING_ERROR), []
    stream, result, error = S.replay(events, export)
    assert error is None and "client_inactivity" in stream.gate.flags and S.KIND not in stream.gate.flags


# (b) the arm-level classifier keeps naming the registered body a `dropped_stream` transport shape (the chain's DNF route for
# every other invalid-output), and every other mapping is untouched.
@pytest.mark.parametrize("error, cause", [
    (dict(type="provider.invalid-output", status=200, response=dict(body=S.BODY)), "dropped_stream"),
    (dict(type="provider.invalid-output", status=200, response=dict(body="{}")), "dropped_stream"),
    (dict(type="provider.transport"), "connection"),
    (dict(type="provider.internal"), "server_error"),
    (dict(type="provider.invalid-request", status=400), None),
])
def test_classify_error_mappings_are_unchanged(error, cause):
    assert ao.classify_error(error) == cause


# (b) a deviating shape reaches the arm as today's `TransportFailure` (a DNF-class incident), not as the candidate.
def test_a_second_error_still_reaches_the_arm_as_a_transport_failure_cause():
    events = S.real_events()
    extra = {"type": "error", "timestamp": events[-1]["timestamp"] + 1, "sessionID": events[-1]["sessionID"],
             "error": copy.deepcopy(events[-1]["error"])}
    stream, result, error = S.replay(events + [extra])
    assert isinstance(error, tg.TransportAbort)
    assert [ao.classify_error(e) for e in stream.errors] == ["dropped_stream", "dropped_stream"]
