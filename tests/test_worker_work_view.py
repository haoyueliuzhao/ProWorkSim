import json
from types import SimpleNamespace

from proworksim.harness_port import HarnessPort
from proworksim.software_context_builder_v230 import compact
from proworksim.software_worker_work_view import DESCRIPTIONS, SCOPE, short_tools, worker_context


def test_view_keeps_current_handoff_failures_and_real_private_recall():
    actor = "member_001"
    state = {
        "actor_id": actor,
        "workspace_reference": {"version_id": "v2"},
        "dynamic_organization": {"work": {"w": {"owner": actor, "depends_on": ["upstream"]}}},
        "current_version_test_coverage": {"report_id": "t1", "passed": False},
    }
    noop = lambda *_: None
    port = HarnessPort(
        SimpleNamespace(observe=lambda: dict(state), tools=lambda: []),
        actor,
        project_id="project",
        public_sink=noop,
        world_sink=noop,
        harness_sink=noop,
    )
    port.tools()
    messages = [{"role": "system", "content": "worker instructions"}]
    observations = []
    for i in range(3):
        state["workspace_reference"] = {"version_id": f"v{i + 2}"}
        if i:
            state["dynamic_organization"] = {
                "work": {"w": {"owner": "member_002", "depends_on": ["upstream"]}}
            }
            state["current_version_test_coverage"] = {"status": "untested", "passed": None}
        observations.append(port.observe())
        messages.append({"role": "user", "content": compact({"observation": observations[-1]})})
    wire = {"tools": [{"function": {"name": "work_history_read"}}], "messages": messages}
    new, manifest = worker_context(wire, actor, "worker", 4, mode="view")
    assert "fallback" not in manifest["work_view"]
    for index in (1, 2):
        prior = json.loads(new["messages"][index]["content"])["prior_work"]
        result = port.call(
            "work_history_read",
            request_key=f"read{index}",
            association=None,
            **prior["work_history_read"],
        )
        assert (
            result["ok"]
            and result["entry"]["payload"]["workspace_reference"]
            == observations[index - 1]["workspace_reference"]
        )
        assert (
            prior["changes"]["current_version_test_coverage"]
            == observations[index - 1]["current_version_test_coverage"]
        )
    d = json.loads(new["messages"][-1]["content"])
    assert d["active_organization_version"] == 4
    assert d["current_work_view"] == {k: v for k, v in observations[-1].items() if k in SCOPE}
    assert all("snapshot_version" not in json.loads(m["content"]) for m in new["messages"][1:])
    assert manifest["work_view"]["audit_by_message"][1]["root"]["snapshot_version"]


def test_compact_tools_only_replace_registered_descriptions():
    ts = [
        {
            "type": "function",
            "function": {"name": k, "description": v[0], "parameters": {"required": ["x"]}},
        }
        for k, v in DESCRIPTIONS.items()
    ]
    result = short_tools(ts)
    for t, u in zip(ts, result, strict=True):
        assert t["function"]["description"] != u["function"]["description"]
        assert {**t["function"], "description": u["function"]["description"]} == u["function"]
    assert short_tools(result) == result
