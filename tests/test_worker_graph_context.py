import json

import pytest

from proworksim.software_context_builder_v230 import compact
from proworksim.software_graph_context import REF, checked_projection, graph_context


def observation(data):
    return {"role": "user", "content": compact(data)}


def delta(value, removed=()):
    return observation({"observation_delta": {"changed": value, "removed": list(removed)}})


def test_unchanged_nodes_remain_resolvable_after_an_owner_change():
    rules = {"instructions": "must verify the candidate " * 20}
    record = {"owner": "member_001", "rules": rules}
    messages = [
        observation({"observation": {"organization_protocol": record}}),
        delta(
            {
                "organization_protocol": {**record, "owner": "member_002"},
                "delivery_status": {"version": 2},
                "pending_diagnosis": "inspect report r2",
            }
        ),
        delta({}, removed=["organization_protocol"]),
        delta({"organization_protocol": record}),
    ]
    wire = {"tools": [{"function": {"name": "read_file"}}], "messages": messages}
    shown, evidence = checked_projection(wire, "member_001")
    assert evidence["references"] == 1
    changed = json.loads(shown["messages"][1]["content"])["observation_delta"]["changed"]
    assert changed["organization_protocol"] == {"owner": "member_002", "rules": {REF: 0}}
    assert shown["messages"][2:] == messages[2:]
    assert graph_context(shown, "member_001", restore=True)[0] == wire
    changed["organization_protocol"]["rules"][REF] = 1
    shown["messages"][1] = delta(changed)
    with pytest.raises(ValueError):
        graph_context(shown, "member_001", restore=True)


def test_summary_and_periodic_snapshot_restart_reference_scope():
    fields = {"delivery_readiness": {"evidence": "old-report " * 40}}
    full = observation({"observation": fields})
    wire = {
        "messages": [
            full,
            {"role": "user", "content": "[Derived private history summary]"},
            delta(fields),
            full,
            delta(fields),
        ]
    }
    shown, evidence = checked_projection(wire, "member_001")
    assert evidence["references"] == 1
    assert shown["messages"][:4] == wire["messages"][:4]
    assert graph_context(shown, "member_001", restore=True)[0] == wire


def test_worker_endpoint_counts_projected_wire_and_preserves_request_binding():
    from types import SimpleNamespace
    from proworksim.software_organization_graph_reference_execution import GraphReferenceEndpoint
    from proworksim.software_organization_v232 import Endpoint
    from proworksim.storage import json_bytes, digest

    def run(cls):
        captured = []

        def count(route, payload):
            captured.append(payload["wire"])
            return {"request_sha256": digest(json_bytes(payload["wire"]))}

        owner = SimpleNamespace(
            trace=SimpleNamespace(branch="test"), current={"graph": 2}, runtime=None
        )
        rules = {"description": "delivery and testing " * 50}
        wire = {
            "tools": [{"function": {"name": "org_status"}}],
            "messages": [
                {"role": "system", "content": "worker"},
                *[
                    observation(
                        {"observation": {"organization_protocol": {"owner": m, "rules": rules}}}
                    )
                    for m in ("001", "002")
                ],
            ],
        }
        result = cls(count, owner).post(
            "/tokenize", {"member_id": "member_001", "team_slot_id": "test", "wire": wire}
        )
        assert result["request_sha256"] == digest(json_bytes(wire))
        return captured[0]

    base = run(Endpoint)
    projected = run(GraphReferenceEndpoint)
    assert projected != base
    assert graph_context(projected, "member_001", restore=True)[0] == base
