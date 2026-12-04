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
