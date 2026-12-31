"""Provenance only (not a test, never collected): how `fixtures/` was minimised and scrubbed from the REAL 2026-11-26
`tg2-m76-x-s2.a1` `rust/react` records (`.s30c-material/reference/`). Run once:
    python -I make_fixtures.py <reference-dir> <fixtures-dir>
Kept: the first live step (a `read`, with usage), the in-flight runaway step (reasoning/text/tool part, shortened), the error
event, the export's matching messages, and the worker-log lines of the two requests the item's window holds. Every long string is
shortened; every home path is replaced by `<HOME>`."""
import json
import re
import sys
from pathlib import Path

HOME = re.compile("/" + "Users" + r"/[^/\s\"\\]+")      # an absolute home path (macOS layout)


def scrub(obj, limit=80):
    if isinstance(obj, str):
        return HOME.sub("<HOME>", obj)[:limit]
    if isinstance(obj, dict):
        return {k: scrub(v, limit) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v, limit) for v in obj]
    return obj


def main(ref, out):
    ref, out = Path(ref), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    events = [json.loads(line) for line in (ref / "transcript/rust__react.events.jsonl").read_text().splitlines()]
    keep = events[0:3] + events[10:]         # step 1 (read, usage) + the final runaway step (start, text, errored tool, error)
    with (out / "rust_react_events.jsonl").open("w") as fh:
        for e in keep:
            fh.write(json.dumps(scrub(e, 80), sort_keys=True) + "\n")
    export = json.loads((ref / "transcript/rust__react.json").read_text())
    msgs = export["messages"]
    mini = dict(info=scrub(export["info"], 80), messages=[scrub(m, 80) for m in (msgs[0], msgs[1], msgs[4], msgs[5])])
    (out / "rust_react_export.json").write_text(json.dumps(mini, indent=1, sort_keys=True) + "\n")
    lines = (ref / "worker_log.window.txt").read_text().splitlines()

    def pick(pattern, n=1, last=False):
        hits = [ln for ln in lines if re.search(pattern, ln)]
        return hits[-n:] if last else hits[:n]
    chosen = []
    chosen += pick(r"Request completed: .*finish_reason=tool_calls", 1)          # the earlier request of the window, completed
    chosen += pick(r"Request started: ", 2, last=True)[-1:]
    chosen += pick(r"Generation queued: request=116fcac00")
    chosen += pick(r"Prefill started: request=116fcac00")
    tele = [ln for ln in lines if "Stream Telemetry" in ln]
    chosen += [tele[0], tele[1], tele[-2], tele[-1]]
    chosen += pick(r"Request failed: ")
    chosen += pick(r"Chat completion stream generation failed")
    (out / "worker_log_window.log").write_text("\n".join(HOME.sub("<HOME>", ln) for ln in chosen) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:3])
