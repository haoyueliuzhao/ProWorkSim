import json
import pytest

from proworksim.software_coordination_observer import CoordinationObserver
from proworksim.software_public_actions import public_action


def event(
    step,
    tool,
    *,
    actor="A",
    task="work",
    code=None,
    context=None,
    command=None,
    result=None,
    **args,
):
    reply = {"ok": code is None, "command_id": command or f"cmd-{step}"}
    if code:
        reply["error"] = {
            "type": "ToolRejection",
            "code": "wrapper",
            "message": "private diagnostic",
            "rejection": {
                "code": code,
                "category": "business_constraint",
                "context": context or {},
            },
        }
    else:
        reply["result"] = result or {}
    return public_action(
        dict(
            worker_id=actor,
            decision=dict(action=tool, arguments=dict(task_id=task, **args)),
            response=reply,
        ),
        step,
    )


def run(*events):
    watcher = CoordinationObserver()
    return [r for e in events for r in watcher.observe(e)]


def test_refusal_provenance_and_unknown_legacy_formats():
    e = event(
        1,
        "begin_work",
        code="work_setup_incomplete",
        body="private worker note",
        context=dict(
            readiness=dict(ready=False, task_id="work", owner="B", gaps=[dict(kind="not_owner")]),
            unpublished="private candidate",
        ),
    )
    assert (e["error"], e["exception_family"], e["error_source"], e["owner"], e["gaps"]) == (
        "work_setup_incomplete",
        "ToolRejection",
        "response.error.rejection.code",
        "B",
        ["not_owner"],
    )
    assert "private" not in json.dumps(e)
    for err, code, source in [
        ({"code": "flat", "type": "Outer"}, "flat", "response.error.code"),
        ({"type": "OldError"}, "OldError", "response.error.type"),
        ("private untyped text", "unspecified", "unspecified"),
    ]:
        e = public_action(dict(worker_id="A", response=dict(ok=False, error=err)), 1)
        assert e["error"] == code and e["error_source"] == source
    assert public_action({}, 1)["status"] == "unknown"


@pytest.mark.parametrize("permission", ["graph_authority", "dynamic_owner_required"])
def test_real_scope_connects_unavailable_channel_and_permission(permission):
    deny = event(1, "send_message", recipient="B", code="dynamic_collaboration_required")
    grant = event(2, "add_collaboration", peer="B", code=permission)
    found = run(deny, grant)
    assert [(r["pattern"], r["observed"]) for r in found] == [
        ("collaboration_channel", ["e1", "e2"])
    ]
    assert found[0]["receipts"][1]["error"] == permission
    assert not run(deny, event(2, "add_collaboration", task="other", peer="B", code=permission))
    assert not run(deny, event(2, "add_collaboration", peer="C", code=permission))


def test_reviewer_link_needs_both_legs_identical_issuer_and_recipient():
    assign = event(1, "assign_verification", reviewer="B", code="graph_authority")

    def send(i, **kw):
        return event(i, "send_message", code="dynamic_collaboration_required", **kw)

    assert [r["pattern"] for r in run(assign, send(2, recipient="B"))] == ["reviewer_contact"]
    assert not run(assign, send(2, recipient="C"))
    assert not run(assign, send(2, actor="B", recipient="A"))
    assert not run(assign, send(2, task="other", recipient="B"))
    # A successful real assignment or message between the two refusals separates them.
    success = event(2, "assign_verification", result=dict(event_sequence=4, reviewer="B"))
    assert not run(assign, success, send(3, recipient="B"))
    assert not run(
        assign,
        event(2, "send_message", recipient="B", result=dict(message_sequence=5)),
        send(3, recipient="B"),
    )
    assert [
        r["pattern"]
        for r in run(
            assign,
            event(
                2,
                "send_message",
                recipient="B",
                result=dict(delivered=False, channel_request=dict(status="pending")),
            ),
            send(3, recipient="B"),
        )
    ] == ["reviewer_contact"]


def test_idempotent_checkpoint_recovery_and_reopening():
    observer = CoordinationObserver()
    a = event(1, "assign_verification", reviewer="B", code="graph_authority")
    assert not observer.observe(a)
    observer = CoordinationObserver.restore(json.loads(json.dumps(observer.checkpoint())))
    assert not observer.observe(dict(a, step=2, id="e2"))
    gap = dict(ready=False, gaps=[{"kind": "independent_reviewer_missing_or_invalid"}])
    first = observer.observe(event(3, "work_readiness", result=gap))
    assert [x["pattern"] for x in first] == ["verification_assignment"]
    assert not observer.observe(event(4, "work_readiness", result=gap))
    assert not observer.observe(event(5, "begin_work", result=dict(event_sequence=7)))
    assert observer.current()
    recovered = observer.observe(
        event(6, "assign_verification", result=dict(reviewer="B", event_sequence=8))
    )
    assert recovered[0]["status"] == "recovered" and not observer.current()
    observer.observe(event(7, "assign_verification", reviewer="B", code="graph_authority"))
    again = observer.observe(event(8, "work_readiness", result=gap))
    assert again[0]["id"] != first[0]["id"]


def test_stale_and_isolated_observations_stay_separate():
    def version(step, n):
        return event(
            step,
            "assign_verification",
            reviewer="B",
            code="graph_authority",
            context={"version": n},
        )

    assert not run(version(1, 4), version(2, 5))
    assert not run(version(1, 4), version(9, 4))
    gap = dict(ready=False, gaps=[dict(kind="not_owner")])
    assert not run(
        event(1, "work_readiness", result=gap), event(2, "work_readiness", actor="B", result=gap)
    )
    unbound = event(1, "locate_work", code="unknown_published_patch", patch_id="p1")
    assert not run(
        unbound, event(2, "read_file", actor="B", code="unknown_published_patch", patch_id="p1")
    )
    assert not run(unbound, event(2, "read_file", code="unknown_published_patch", patch_id="p2"))
    assert (
        run(unbound, event(2, "read_file", code="unknown_published_patch", patch_id="p1"))[0][
            "pattern"
        ]
        == "published_input"
    )


def test_adoption_is_tied_to_reviewer_and_patch_and_requires_real_integration():
    def blocked(n, patch="p", actor="B"):
        return event(
            n, "org_review_patch", actor=actor, patch_id=patch, code="review_requires_adoption"
        )

    def integrate(n, conflicts=0, actor="B"):
        return event(
            n, "integrate_patch", actor=actor, patch_id="p", result={"conflict_count": conflicts}
        )

    assert not run(blocked(1), blocked(2, patch="other"))
    assert not run(blocked(1), blocked(2, actor="A"))
    assert not run(blocked(1), integrate(2), blocked(3))
    assert run(blocked(1), integrate(2, 1), blocked(3))[0]["pattern"] == "review_adoption"
    states = run(blocked(1), blocked(2), integrate(3, actor="A"), integrate(4))
    assert [(x["status"], x.get("closing_receipt")) for x in states] == [
        ("candidate", None),
        ("recovered", "e4"),
    ]


def test_known_owner_gets_a_real_turn_but_cannot_hold_the_opportunity_forever():
    start = [
        event(1, "accept_transfer", actor="B", result={"owner": "B", "event_sequence": 1}),
        event(2, "send_message", recipient="B", code="dynamic_collaboration_required"),
        event(3, "add_collaboration", peer="B", code="dynamic_owner_required"),
    ]
    assert [r["status"] for r in run(*start)] == ["awaiting_owner"]
    recovered = run(
        *start,
        event(
            4,
            "add_collaboration",
            actor="B",
            peer="A",
            result={"message_and_handoff_enabled": True},
        ),
    )
    assert [r["status"] for r in recovered] == ["awaiting_owner", "recovered"]
    assert recovered[-1]["prior_status"] == "awaiting_owner"
    assert run(*start, event(4, "read_file", actor="B"))[-1]["status"] == "candidate"
    assert (
        run(*start, event(4, "read_file", actor="C"), event(5, "read_file", actor="C"))[-1][
            "escalation_receipt"
        ]
        == "e5"
    )
    observer = CoordinationObserver()
    for e in start:
        observer.observe(e)
    resumed = CoordinationObserver.restore(json.loads(json.dumps(observer.checkpoint())))
    assert not resumed.current()
    assert resumed.observe(event(4, "read_file", actor="B"))[0]["status"] == "candidate"


def test_reverse_message_does_not_prove_the_blocked_route_recovered():
    observed = run(
        event(1, "send_message", recipient="B", code="dynamic_collaboration_required"),
        event(2, "add_collaboration", peer="B", code="graph_authority"),
        event(3, "send_message", actor="B", recipient="A", result={"message_sequence": 7}),
        event(4, "send_message", recipient="B", result={"message_sequence": 8}),
    )
    assert [(r["status"], r.get("closing_receipt")) for r in observed] == [
        ("candidate", None),
        ("recovered", "e4"),
    ]


def test_single_upstream_readiness_is_logged_and_becomes_an_alert_on_corroboration():
    from proworksim.software_open_anomalies import actionable_seeds, seeds

    gap = event(
        1,
        "work_readiness",
        result={"ready": False, "gaps": [{"kind": "upstream_patch_not_adopted"}]},
    )
    assert seeds([gap]) == [("A2", ["e1"])] and not actionable_seeds([gap])
    assert not run(gap, event(2, "work_readiness", result={"ready": True}))
    hits = run(gap, event(2, "begin_work", code="dynamic_dependency_not_ready"))
    assert hits[0]["pattern"] == "dependency" and hits[0]["observed"] == ["e1", "e2"]


def test_native_gates_keep_idle_member_signals_and_do_not_bypass_recovery():
    from proworksim.software_osa_events_v264 import Events

    native = Events()
    work = dict(observe_authority=True, graph_version=1, owned_packages=[])

    def outcome(tool, reply):
        return dict(
            worker_id="B",
            decision=dict(action=tool, arguments={"task_id": "w"}),
            response={"command_id": "test-call", **reply},
        )

    self_service = outcome(
        "add_collaboration", dict(ok=False, error={"rejection": {"code": "dynamic_owner_required"}})
    )
    assert native.observe(1, self_service, work) is None
    unready = outcome(
        "work_readiness",
        dict(
            ok=True,
            result={"ready": False, "owner": "B", "gaps": [{"kind": "upstream_not_current"}]},
        ),
    )
    assert native.observe(2, unready, work) is None
    idle = outcome(
        "work_readiness",
        dict(ok=True, result={"ready": False, "owner": "A", "gaps": [{"kind": "not_owner"}]}),
    )
    assert native.observe(3, idle, work)["type"] == "workload"
    assert (
        native.observe(4, outcome("send_message", dict(ok=False, error="legacy error")), work)
        is None
    )
