"""Replay the final owner's last real request on both diagnosis cases."""

import json
from pathlib import Path
from proworksim.software_context_builder_v230 import object_text
from proworksim.software_osa_closeout import closeout_context

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/r3/OSA-P2.2"
for iid, expected in (
    ("pytest-dev__pytest-7236", "run_tests"),
    ("matplotlib__matplotlib-26342", "read_test_result"),
):
    calls = []
    for p in (RUN / iid).glob("episode/telemetry/worker/*/manifest.json"):
        m = json.loads(p.read_bytes())
        if m["actor"] == "member_001":
            calls.append((int(m["opportunity"].rsplit("-", 1)[1]), p, m))
    replay = []
    for turn, p, m in sorted(calls):
        if turn < 79:
            continue
        raw = json.loads(p.with_name("original.json").read_bytes())
        shown, meta = closeout_context(raw, m["actor"], "worker", m["org_graph_version"])
        gap = object_text(shown["messages"][meta["snapshots"][-1]["index"]]["content"])[
            "delivery_gap"
        ]
        assert gap["source_reference"]["version_id"] == "v6" and gap["next_tool"] == expected
        if expected == "read_test_result":
            assert gap["arguments"]["report_id"] == gap["report_id"]
        replay.append((turn, gap["available_team_tokens"]))
    assert [turn for turn, _ in replay] == [79, 81, 83, 85, 87]
    print(iid, expected, replay)
