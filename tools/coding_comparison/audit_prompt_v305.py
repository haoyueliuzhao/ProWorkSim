"""Check actual planner requests and the historical handoff counterexample, without generating."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_autonomous_v305 as run

old = run.old
task = run.TASKS[0]
ep = run.GEN / "F0" / task
path = next(ep.glob("opening-api/draft/api/*/request.json"))
req = old.read(path)
wire = req.get("payload", req)
wire = wire.get("wire", wire)
assert wire["messages"][0]["content"] == run.OPEN
body = json.loads(wire["messages"][-1]["content"])
assert body["organization_experience"] == [] and body["public_state"]["task"] == task
meson = "fb-16bb4920f9315250"
prior = old.GEN.with_name("osa-matched-experience-v304")
src = next((prior / "O0" / meson).glob("opening-api/repair/api/*/response.json"))
plan = json.loads(old.read(src)["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])
pk = run.team.packet(run.pilot.row_for(meson))
try:
    run.pilot.opening.compile_execution(pk, plan)
except ValueError as exc:
    error = str(exc)
else:
    raise AssertionError("Original invalid graph accepted")
packages = {p["id"]: p for p in plan["packages"]}
changed = []
for edge in plan["relations"]:
    if edge["kind"].startswith("handoff"):
        upstream, downstream = packages[edge["upstream"]], packages[edge["downstream"]]
        if upstream["recipient"] != downstream["owner"]:
            changed.append(upstream["id"])
            upstream["recipient"] = downstream["owner"]
_, ops = run.pilot.opening.compile_execution(pk, plan)
assert len(changed) == 2 and ops
old.save(
    run.DEST / "prompt-replay.json",
    dict(
        live_opening_request=str(path.relative_to(old.ROOT)),
        matches_frozen_text=True,
        history_cards=0,
        meson_source=str(src.relative_to(old.ROOT)),
        original_error=error,
        changed_recipients=changed,
        corrected_graph_compiles=True,
        interpretation="Mechanical counterexample, not a new Meson model decision",
    ),
)
