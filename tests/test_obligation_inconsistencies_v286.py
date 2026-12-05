from copy import deepcopy

from proworksim.software_obligation_inconsistencies import observe
from proworksim.software_experience_applicability import lifecycle


def state():
    return dict(
        project_graph={},
        obligation_graph={"a": {}, "b": {}},
        organization_graph=dict(
            version=4,
            members={"m": "live", "n": "live"},
            work={
                "a": {"owner": "m", "completed": True},
                "b": {"owner": "n", "dependencies": ["a"], "readiness": "blocked"},
            },
        ),
    )


def test_references_and_uncertain_control():
    s = state()
    s["project_graph"]["candidate_validation"] = {
        "stage": "VERIFIED",
        "source_reference": {"v": 2},
        "exact_final_test": {"source_reference": {"v": 1}, "execution_status": "FAILED"},
        "semantic_status": "VERIFIED",
    }
    s["execution_access"] = {"n": {"writable_packages": []}}
    s["organization_graph"]["members"]["n"] = "retired"
    flags = observe(s)
    assert {
        "dependency",
        "wrong_review_version",
        "permission",
        "orphaned",
    } <= {v["kind"] for v in flags}
    assert all(
        v["source_id"] and v["scope"] and not v["confirmed"] and not v["may_mutate"] for v in flags
    )
    assert "contradictory_verification" not in {v["kind"] for v in flags}
    s["project_graph"]["candidate_validation"]["exact_final_test"]["source_reference"]={"v":2}
    assert "contradictory_verification" in {v["kind"] for v in observe(s)}
    s = state()
    s["organization_graph"]["work"]["b"]["readiness"] = "ready"
    assert observe(s) == []


def test_distinguish_team_spend_and_exclusive_responsibility():
    s = state()
    r = dict(active=True, exclusive=True, organization_version=4, sequence=1, member="m")
    a = dict(
        eligible_worker_actions=[],
        enumeration_complete=True,
        settled_team_tokens=12,
        receipt_id="first",
        step=2,
        organization_version=4,
    )
    old = {"obligation_activity": {"b": a}}
    new = deepcopy(old)
    new["obligation_activity"]["b"].update(step=3, settled_team_tokens=22, receipt_id="next")
    new["exclusive_ownership_receipts"] = {"b": [r, {**r, "member": "n", "sequence": 2}]}
    kinds = {v["kind"] for v in observe(s, activity=new, previous_activity=old)}
    assert {"duplicate_ownership", "charged_without_visible_action"} <= kinds
    new["exclusive_ownership_receipts"]["b"][1]["exclusive"] = False
    new["obligation_activity"]["b"]["enumeration_complete"] = False
    assert {v["kind"] for v in observe(s, activity=new, previous_activity=old)} == {"dependency"}


def test_one_observation_does_not_promote():
    assert (
        lifecycle(
            {"effect": "Unknown"},
            reviews=[dict(task="t", source="s", reviewer="a", adopted=True, verified=True)],
        )
        == "Hypothesis"
    )
