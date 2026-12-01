"""Controls for report lookup, duplicate events and separation of acceptance and validation."""

import json
from types import SimpleNamespace
from pathlib import Path
from proworksim import software_osa_verification_v255_1 as mod


def run():
    o = mod.Observer(None, "coverage", 5)
    o.rt = SimpleNamespace(opportunities=0)
    o.w = SimpleNamespace(dynamic=lambda: {"active_work": {}})
    o.record = lambda *args, **kwargs: None
    ref = {"object_id": "tree", "version_id": "v2"}
    c = dict(
        producer="p",
        recipient="q",
        work_package="w",
        target=ref,
        requirements=["r"],
        fields=["observed"],
        decision_key="d",
        role="verify",
    )
    o.contracts["d"] = c
    o.activated_at["d"] = 0

    def event(actor, op, args, r):
        o.rt.opportunities += 1
        e = dict(
            worker_id=actor,
            decision=dict(action=op, arguments=args),
            response=dict(ok=True, result=r, command_id=str(o.rt.opportunities)),
        )
        o.track_product(e)
        return e

    event(
        "p", "run_tests", {}, dict(source_reference=ref, executed=True, report_id="T", passed=True)
    )
    b = json.dumps(
        dict(decision_key="d", requirement_id="r", evidence_id="T", observed="public test passed")
    )
    args = {
        "body": "My observations:\n" + b + "\n" + b.replace('"r"', '"invalid_scope"'),
        "task_id": "w",
    }
    reply = dict(message_sequence=25, task_id="w", recipient="q")
    event("wrong", "send_message", args, reply)
    assert not o.report_use.messages
    e = event("p", "send_message", args, reply)
    o.track_product(e)
    assert len(o.report_by_id(25)["claims"]) == 1
    assert o.report_by_id(25, "q")["body"] == args["body"] and "body" not in o.report_by_id(25)
    try:
        o.report_by_id(25, "third")
    except PermissionError:
        pass
    else:
        raise AssertionError("Foreign addressed content leaked")
    event("q", "read_work_event", {}, dict(sequence=25))
    assert not o.report_by_id(25)["references"]
    event("q", "fix_patch", dict(message="Uses msg:25"), dict(patch_id="P", source_reference=ref))
    info = o.report_by_id(25)
    assert info["same_version_acceptances"] and not info["validated"] and not info["integrated"]
    event(
        "other", "integrate_patch", {}, dict(patch_id="P", conflict_count=0, source_reference=ref)
    )
    assert o.report_by_id(25)["integrated"] and not o.report_by_id(25)["validated"]
    event(
        "q",
        "run_tests",
        {},
        dict(source_reference=ref, report_id="generic", passed=True, executed=True),
    )
    assert not o.report_by_id(25)["validated"]
    return dict(
        duplicate_suppressed=True,
        history_lookup_acl=True,
        foreign_receipt_rejected=True,
        reference_distinct_from_validation=True,
        actual_integration_required=True,
        generic_pass_not_validation=True,
    )


if __name__ == "__main__":
    path = (
        Path(__file__).resolve().parents[2]
        / "artifacts/osa-verification-v256/history-controls.json"
    )
    path.write_text(json.dumps(run(), indent=2) + "\n")
