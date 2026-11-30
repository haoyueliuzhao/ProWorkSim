"""Replay the legacy test observer using only the acting member's then-visible work scope."""

import json
from pathlib import Path
from proworksim.software_failure_graph_v246 import FailureProjectGraph
from proworksim.software_anomaly_graph_v226 import TESTS

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/osa-closeout25-v1/OSA-closeout"
rows = []
for ep in sorted(RUN.glob("*/episode")):
    graph = FailureProjectGraph()
    states = {
        int(p.parent.name): json.loads(p.read_bytes()) for p in ep.glob("decisions/*/state.json")
    }
    result = json.loads((ep / "result.json").read_bytes())
    acts = json.loads((ep / "boundary.json").read_bytes())["outcomes"]
    bystep = {}
    for f in ep.glob("telemetry/worker/*/manifest.json"):
        m = json.loads(f.read_bytes())
        step = int(m["opportunity"].rsplit("-", 1)[-1])
        bystep[step] = f
    detected = []
    unmapped = 0
    for step, o in enumerate(acts, 1):
        a = (o.get("decision") or {}).get("action")
        if a not in TESTS:
            continue
        f = bystep.get(step)
        if not f:
            unmapped += 1
            continue
        wire = json.loads(f.with_name("original.json").read_bytes())
        obs = {}
        for msg in reversed(wire["messages"]):
            raw = msg.get("content")
            if msg["role"] == "user" and isinstance(raw, str) and raw.startswith("{"):
                obj = json.loads(raw)
                if isinstance(obj.get("observation"), dict):
                    obs = obj["observation"]
                    break
        d = obs.get("dynamic_organization", {})
        leaves = [
            t
            for t, v in d.get("work", {}).items()
            if not v["children"] and not v.get("completion_current")
        ]
        package = d.get("active_work", {}).get(o["worker_id"]) or (
            leaves[0] if len(leaves) == 1 else None
        )
        graph.observe(step, o, package)
        cmd = (o.get("response") or {}).get("command_id")
        for node in graph.nodes.values():
            if node["state"] == "needs_decision" and node["window"][-1] == cmd:
                state = states.get(step, {})
                match = state.get("project_graph", {}).get("incident", {}).get("id") == node["id"]
                detected.append(
                    dict(
                        step=step,
                        id=node["id"],
                        exact_archived_incident=match,
                        assessment=next(
                            (x["status"] for x in result["decisions"] if x["opportunity"] == step),
                            None,
                        ),
                    )
                )
                graph.decided([node], dict(observed_opportunity=step))
    rows.append(dict(task=ep.parent.name, detected=detected, unmapped_test_actions=unmapped))
out = ROOT / "artifacts/osa-coverage-v1/incident-replay.json"
out.write_text(json.dumps(rows, indent=2) + "\n")
all_events = [e for r in rows for e in r["detected"]]
print(
    "detected",
    len(all_events),
    "exact",
    sum(e["exact_archived_incident"] for e in all_events),
    "without decision",
    sum(e["assessment"] is None for e in all_events),
    "unmapped",
    sum(r["unmapped_test_actions"] for r in rows),
)
