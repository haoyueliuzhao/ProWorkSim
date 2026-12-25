"""Read prior tool observations, never scores or model reasoning. No resampling."""

import json
import sys
from pathlib import Path
from proworksim_coding.incident_response import dependency

root = Path(sys.argv[1]) / "generation/D/sympy__sympy-21612"
events = json.loads((root / "timeline.json").read_text())
counts = {}
triggers = []
hits = []
for e in events:
    if e["event_type"] != "check_result" or e["status"] != "possible_error":
        continue
    action = events[e["source_event"] - 1]
    folder = root / "calls" / e["actor"]
    ids = {
        c["id"]
        for f in folder.glob("*/response.json")
        if (r := json.loads(f.read_text()))["id"] in action["requests"]
        for c in r["choices"][0]["message"].get("tool_calls", [])
    }
    text = next(
        m["content"][0]["text"]
        for f in folder.glob("*/request.json")
        for m in json.loads(f.read_text())["messages"]
        if m.get("tool_call_id") in ids
    )
    module = dependency(
        dict(
            tool="terminal", exit_code=e["exit_code"], output=text[:3000], output_tail=text[-3000:]
        )
    )
    if module:
        hits.append([e["event_id"], e["actor"], module])
        n = counts[module] = counts.get(module, 0) + 1
        if n >= 2 and n & (n - 1) == 0:
            triggers.append(e["event_id"])
assert triggers == [30, 196] and counts == {"antlr4": 4}
print(
    json.dumps(
        dict(
            observed=hits,
            thresholds=triggers,
            model_calls=0,
            scope="Historical dependency identification only. No simulated OSA choices or grades.",
        ),
        indent=2,
    )
)
