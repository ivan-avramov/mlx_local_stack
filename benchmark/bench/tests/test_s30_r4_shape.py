"""S30 (C397) — the registered tool_call_runaway shape as the real engine emitted it in rehearsal R4 (2026-11-27, `20261127c`,
X, rust/say at max_tokens 560): the in-flight message's export content is [reasoning, tool (error, input {}), text] — the raw
`<tool_call>` text part FOLLOWS the errored tool part. The 2026-11-26 rust/react record had the tool part last. Both are the same
model outcome; the probe must end both with the candidate, never the old transport abort. Fixtures: the R4 records, scrubbed of
home paths and shortened (as `s30c_frozen/make_fixtures.py` does)."""
import json
from pathlib import Path

from bench import token_turn_gate as tg
from bench.tests.s30c_frozen import support as S

FIX = Path(__file__).parent / "fixtures_s30_r4"


def _records():
    events = [json.loads(line) for line in (FIX / "r4_say_events.jsonl").read_text().splitlines()]
    return events, json.loads((FIX / "r4_say_export.json").read_text())


def test_the_real_r4_shape_ends_in_the_candidate_not_a_transport_abort():
    events, export = _records()
    stream, result, exc = S.replay(events, export)
    assert exc is None, exc
    assert tg.RUNAWAY_CANDIDATE in (stream.gate.flags | {stream.gate.primary})


def test_a_second_failed_tool_part_in_the_message_still_refuses():
    events, export = _records()
    last = [m for m in export["messages"] if isinstance(m, dict) and m.get("type") == "assistant"][-1]
    tool = next(c for c in last["content"] if c.get("type") == "tool")
    last["content"].append(json.loads(json.dumps(tool)) | {"id": "another-part"})
    _stream, _result, exc = S.replay(events, export)
    assert isinstance(exc, tg.TransportAbort)
