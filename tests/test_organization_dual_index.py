"""Regression controls for the boundary between project facts and actionable organization needs."""

from copy import deepcopy
import json
from pathlib import Path

import pytest
from proworksim import software_organization_dual_index as index
from proworksim import software_organization_pattern_index as original

BASE = Path(__file__).resolve().parents[1] / "artifacts/osa-pattern-index-v287/v288/states"


def state():
    return json.loads((BASE / "1.json").read_text())


def test_pending_blocker_without_current_trigger_and_early_unverified_target():
    s = state()
    assert s["project_graph"].get("triggering_channel_message") is None
    candidates = index.relations(s)
    assert {r["kind"] for r in candidates} == {"collaboration"}
    assert all(r["strength"] == "pending_and_scoped_blocker" for r in candidates)
    s["project_graph"]["work_product_states"]["work_root"]["open_blockers"][0]["request"] = (
        "another"
    )
    assert not index.relations(s)


def test_delivered_or_closed_is_not_a_blocked_exchange():
    s = state()
    r = s["project_graph"]["channel_requests"][0]
    s["project_graph"]["triggering_channel_message"] = dict(
        request=r["id"],
        tasks=r["tasks"],
        sender=r["sender"],
        recipient=r["recipient"],
        delivered=True,
    )
    assert not index.relations(s)
    s["project_graph"]["triggering_channel_message"]["delivered"] = False
    assert index.relations(s)[0]["strength"] == "undelivered_receipt"
    s["organization_graph"]["work"]["work_root"]["completed"] = True
    assert not index.relations(s)


def test_explicit_unknown_can_be_retrieved_but_budget_exclusion_cannot():
    s = state()
    menu = s["candidates"]
    choice = next(k for k, c in menu.items() if original.family(c["operations"]) == "diagnosis")
    ops = menu[choice]["operations"]
    case = dict(
        id="e1",
        task="t",
        repo="elsewhere",
        stage="response",
        signature=dict(stage="older", project=[], organization=[]),
        family="diagnosis",
        expected={"artifact": menu[choice]["artifact"]},
        operations=ops,
        actual={},
    )
    hits = index.retrieve([case], s, "R3", "target")
    assert hits and hits[0]["applicability"] == "Unknown" and hits[0]["pattern"] is None
    assert not index.retrieve([case], s, "R3", "elsewhere")
    s["resources"]["available_tokens"] = 1
    assert not index.retrieve([case], s, "R3", "target")


def test_all_axes_single_and_ordered_combinations():
    # Expressibility only. No solitary operation is presumed executable outside an authorized plan.
    kinds = ("JOIN", "ROLE", "OWNER", "LINK", "DEPEND", "VERIFY", "INTEGRATE", "TURN")
    ops = [{"dimension": d, "operation": k} for d, k in zip(original.DIMS, kinds, strict=True)]
    for i, op in enumerate(ops):
        assert original.vector([op])[op["dimension"]]["positions"] == [0]
        assert original.vector(ops)[op["dimension"]]["positions"] == [i]
    s = state()
    s["candidates"] = {
        k: dict(operations=v, base_version=0, target_version=len(v))
        for k, v in (("join", ops[:1]), ("rest", ops[1:]), ("approved", ops))
    }
    s["organization_graph"]["version"] = 0
    assert original.compose(s, "join", "rest")["operations"] == ops
    with pytest.raises(ValueError):
        original.compose(s, "rest", "join")
    with pytest.raises(ValueError):
        original.compose(s, "KEEP", "join")
    # A differently named approval for the reverse sequence is not inferred.
    assert index.operations_key(ops) != index.operations_key(list(reversed(ops)))


def test_dependency_blocker_must_name_a_completed_predecessor_and_current_open_leaf():
    s = state()
    w = s["organization_graph"]["work"]["work_root"]
    w["dependencies"] = ["up"]
    s["organization_graph"]["work"]["up"] = {**deepcopy(w), "completed": True, "dependencies": []}
    status = s["project_graph"]["work_product_states"]["work_root"]
    status["open_blockers"] = [dict(reason="dependency", upstream="somewhere_else")]
    assert not any(r["kind"] == "dependency" for r in index.relations(s))
    status["open_blockers"][0]["upstream"] = "up"
    assert any(r["kind"] == "dependency" for r in index.relations(s))
    s["organization_graph"]["work"]["up"]["completed"] = False
    assert not any(r["kind"] == "dependency" for r in index.relations(s))


def test_version_mismatch_is_observable_but_equal_tree_is_counterevidence():
    s = state()
    cv = s["project_graph"]["candidate_validation"]
    cv["exact_final_test"] = {
        "source_reference": {"object_id": "other", "version_id": "old"},
        "tree_hash": "old-tree",
    }
    assert any(r["kind"] == "verification_delivery" for r in index.relations(s))
    cv["exact_final_test"]["tree_hash"] = cv["tree_hash"]
    assert not any(r["kind"] == "verification_delivery" for r in index.relations(s))
