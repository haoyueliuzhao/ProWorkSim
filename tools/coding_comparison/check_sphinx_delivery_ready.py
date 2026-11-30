"""Verify last-stage delivery hints on locked trajectories, including failed-test control."""

import json
from pathlib import Path
from proworksim.software_osa_delivery_ready import ready_context
from proworksim.software_context_builder_v230 import object_text

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "runs/coding-baselines-25-20261130/generation/osa-closeout25-v1/OSA-closeout"
for iid, targets in (
    ("sphinx-doc__sphinx-9230", {88: "complete_work", 90: "submit_integration"}),
    ("sphinx-doc__sphinx-8621", {86: "run_tests", 88: "read_test_result"}),
):
    found = {}
    for p in (BASE / iid).glob("episode/telemetry/worker/*/manifest.json"):
        m = json.loads(p.read_bytes())
        n = int(m["opportunity"].rsplit("-", 1)[1])
        if n not in targets or m["actor"] != "member_001":
            continue
        shown, meta = ready_context(
            json.loads(p.with_name("original.json").read_bytes()),
            m["actor"],
            "worker",
            m["org_graph_version"],
        )
        found[n] = object_text(shown["messages"][meta["snapshots"][-1]["index"]]["content"])[
            "delivery_gap"
        ]["next_tool"]
    assert found == targets
    print(iid, found)
