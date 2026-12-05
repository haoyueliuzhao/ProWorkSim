from copy import deepcopy

import pytest

from proworksim import software_conditional_experience as mem
from proworksim import software_organization_design as org
from proworksim import software_organization_evidence as evidence
from proworksim import software_peer_findings as findings


def packet():
    return dict(
        task="public",
        base_commit="base",
        issue="Preserve public output at zero.",
        obligations=[dict(id=k) for k in ("R1", "R2")],
        code=[],
        relations=[],
        confirmed_prerequisites=[],
        candidate_member=dict(eligible=True),
        team_tokens=5_000_000,
    )


def test_responsibility_and_single_package_alias():
    pk = packet()
    d = org.simple(pk)
    p = d["packages"][0]
    p["verification"] = dict(
        reviewer=org.native.B,
        target="published_patch",
        behavior="Verify both obligations independently.",
    )
    d["reason"] = "long public reasoning " * 100
    graph, ops = org.compile_design(pk, d)
    assert graph["packages"][0]["scope"] == ["R1", "R2"]
    assert org.worker_brief(pk, d, org.native.B)["duties"][0]["package"] == "work_root"
    assert "VERIFY" in {o["operation"] for o in ops}
    p["verification"]["target"] = "owner_candidate"
    assert org.diagnosis(pk, d)
    p["verification"]["target"] = "published_patch"
    d["packages"].append(deepcopy(p))
    assert org.diagnosis(pk, d)


def test_structural_json_and_resource_boundary():
    pk = packet()
    d = org.simple(pk)
    del d["ownership"]["R2"]
    assert org.diagnosis(pk, d)["field"] == ["ownership"]
    d = org.simple(pk)
    d["join"] = dict(
        distinct_work="Inspect another entry", recipient=org.native.A, exit_after="Report finding"
    )
    assert org.diagnosis(pk, d)
    wire = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "submit_organization",
                                "arguments": '{"R1":1,"R1":2}',
                            }
                        }
                    ]
                }
            }
        ]
    }
    with pytest.raises(ValueError, match="Duplicate JSON"):
        org.parse(wire)


def record():
    flags = mem.context("opening", packet())
    return dict(
        id="opening",
        kind="OpeningExperience",
        active=True,
        required=[],
        excluded=[],
        situation=flags,
        contexts=[flags],
        intervention=dict(operations=["KEEP"]),
        expected_product="named diagnosis",
        outcome=dict(
            formed=None, delivered=None, adopted=None, verified=None, correct_delivery=True
        ),
        evidence=dict(level="E2", sources=[{"source": "receipt"}]),
        effect="Unknown",
        advice="Consider current owner",
        boundary="No causal evidence.",
    )


def test_versions_counterexamples_and_retrieval(tmp_path):
    r = record()
    c = dict(r, id="counter", kind="Counterexample", against="opening")
    v1 = mem.seal(tmp_path, [r, c])
    assert mem.seal(tmp_path, [r, c]) == v1
    r2 = dict(r, boundary="Do not repeat a finished check")
    v2 = mem.seal(tmp_path, [r2, c], parent=v1)
    assert v1 != v2 and mem.load(tmp_path, v1)["opening"] == r
    with pytest.raises(ValueError):
        mem.seal(tmp_path, [r], parent=v1)
    assert mem.retrieve(mem.load(tmp_path, v2), "opening", packet())[0]["negative_evidence"]
    r["excluded"] = [dict(axis="organization", fact="opening_two_workers")]
    assert mem.retrieve({"opening": r}, "opening", packet()) == []
    r["effect"] = "Effective"
    with pytest.raises(ValueError):
        mem.validate(r)


def test_candidate_requires_real_ordered_anchors():
    raw = dict(
        worker_id="member_002",
        decision=dict(action="read_file", arguments={}),
        response=dict(ok=False, error=dict(rejection=dict(code="graph_authority"))),
    )
    e = evidence.project_action(raw, 1)
    assert e["error"] == "graph_authority"
    with pytest.raises(ValueError):
        evidence.typed_candidate(
            "new", [e, e], scope="P", alternative="normal work", falsifier="scope changes"
        )
    r = evidence.typed_candidate(
        "new", [e], scope="P", alternative="normal work", falsifier="scope changes"
    )
    assert r["status"] == "candidate" and not r["activated"]


def test_native_optional_finding_use(monkeypatch):
    import proworksim.software_work_test_evidence as test_evidence

    monkeypatch.setattr(test_evidence, "node_outcomes", lambda ev, files: {"test_case": "passed"})
    a, b = org.native.A, org.native.B
    ref = dict(object_id="obj", version_id="v2")
    item = dict(sequence=1, sender=b, recipient=a, reported_paths=["sample.py"])
    edit = dict(sequence=2, kind="edit", actor_id=a, source_reference=ref, paths=["sample.py"])
    test = dict(
        worker_id=a,
        source_reference=ref,
        execution_status="PASSED",
        requirement_claims=[dict(oracle_verified=True, matched_nodes={"test_case": "passed"})],
    )

    class World:
        state = {"software_events": [{}, edit, {}]}

        def audit_state(self):
            return {"peer_findings": {"1": item}, "tests": {"3": test}}

        def org_current_identity(self, actor):
            return {"source_reference": ref}

        def _bundle(self, *args, **kwargs):
            return None, None, {"files": {"sample.py": "fixed"}}

        def org_reject(self, msg, code):
            raise ValueError(code)

    reply = dict(
        sequence=1,
        disposition="checked",
        reason="Used the diagnostic.",
        node="test_case",
        test_sequence=3,
        applied_action_sequence=2,
    )
    args = dict(recipient=b, finding_response=reply)
    _, result = findings.response(World(), a, args)
    assert result["adoption"]["verified"] and result["adoption"]["action_sequence"] == 2
    edit["actor_id"] = b
    with pytest.raises(ValueError, match="finding_adoption_source"):
        findings.response(World(), a, args)
    edit["actor_id"] = a
    reply["applied_action_sequence"] = 3
    with pytest.raises(ValueError, match="finding_adoption_order"):
        findings.response(World(), a, args)
    del reply["applied_action_sequence"]
    assert "adoption" not in findings.response(World(), a, args)[1]
