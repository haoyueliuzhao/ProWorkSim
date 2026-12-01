"""Zero-provider controls for actor, recipient, package, version, type and lifecycle matching."""

import json
from pathlib import Path
from types import SimpleNamespace
from proworksim import software_osa_contract_v251 as p


def run():
    o = p.Observer(None, "coverage", 5)
    captured = []
    o.record = lambda name, **data: captured.append(name)
    o.rt = SimpleNamespace(opportunities=0)
    version = {"object_id": "source", "version_id": "v1"}
    c = dict(
        work_package="w",
        role="verify",
        target=version,
        producer="p",
        recipient="q",
        requirements=["r"],
        fields=p.FIELDS["verify"],
        decision_key="d",
    )
    o.contracts["d"] = c

    def event(who, action, result, args=None):
        o.rt.opportunities += 1
        e = dict(
            worker_id=who,
            decision=dict(action=action, arguments=args or {}),
            response=dict(ok=True, command_id="cmd" + str(o.rt.opportunities), result=result),
        )
        o.progress.observe(o.rt.opportunities, e)
        o.track_product(e)

    event("p", "read_file", dict(source_reference=version))
    assert o.progress.last_progress == 0 and o.progress.transitions["activity"] == 1
    event(
        "p",
        "run_tests",
        dict(source_reference=version, executed=True, report_id="test", passed=True),
    )
    assert o.progress.last_progress == 2
    result = dict(message_sequence=10, recipient="q", task_id="w")
    b = dict(
        decision_key="d",
        requirement_id="r",
        evidence_id="test",
        input="X()",
        expected="1",
        observed="0",
    )

    def send(actor, result, body):
        event(actor, "send_message", result, dict(body=json.dumps(body)))

    send("wrong", result, b)
    send("p", {**result, "recipient": "third"}, b)
    send("p", {**result, "task_id": "other"}, b)
    send("p", result, {**b, "evidence_id": "cmd1"})
    event(
        "p",
        "run_tests",
        dict(
            source_reference={**version, "version_id": "v2"},
            executed=True,
            report_id="other",
            passed=True,
        ),
    )
    send("p", result, {**b, "evidence_id": "other"})
    assert not captured
    send("p", result, b)
    event("q", "read_work_event", dict(sequence=10))
    assert captured == ["ARTIFACT_PRODUCED", "ARTIFACT_READ"]
    event("q", "replace_file", dict(source_reference=version))
    ident = "cmd" + str(o.rt.opportunities)
    send(
        "q",
        {**result, "recipient": "p", "message_sequence": 11},
        dict(decision_key="d", uses_message=10, action_id=ident),
    )
    event(
        "q",
        "run_tests",
        dict(
            source_reference=version,
            executed=True,
            passed=True,
            report_id="confirm",
            report_event={"sequence": 20},
        ),
    )
    assert captured[-1] == "ADOPTED"
    event(
        "q",
        "record_public_check",
        dict(
            requirement_id="r",
            test_sequence=20,
            source_reference=version,
            binding_sequence=21,
            executed=True,
            passed=True,
        ),
    )
    assert captured[-2:] == ["ADOPTED", "VALIDATED"]
    for status in ("KEEP", "ABSTAIN"):
        o.feedback({}, dict(status=status), {})
        assert o.follow is None
    return dict(strict_attribution_controls=True, paid_calls=0)


def sdk_control(w, rt, root):
    from check_membership_v247 import answer
    from proworksim.software_organization_patch_v247 import apply, snapshot
    from run_dynamic_panel_v248 import Signals

    o = p.Observer(None, "coverage", 5)
    o.attach(
        w,
        rt,
        {"requirements": [{"id": "behavior", "exact_public_quote": "update sample.py"}]},
        root,
        Signals(),
        {"problem_statement": "update sample.py"},
    )

    def state(evidence=None):
        return p.public_state(
            w, rt, {"coverage": o.envelope("scripted control"), **(evidence or {})}, "O-DYNAMIC"
        )

    def select(op, extra=None, evidence=None):
        st = state(evidence)
        key, c = next(
            (k, c)
            for k, c in st["candidates"].items()
            if any(x["operation"] == op for x in c["operations"]) and (extra is None or extra(c))
        )
        rec = apply(w, rt, st, answer(st, key))
        assert rec["status"] == "CHANGE", rec
        return rec, c

    rec, c = select(
        "ROLE", lambda c: any(x.get("role") == "regression_auditor" for x in c["operations"])
    )
    o.activate(rec, c)
    assert o.contracts[rec["key"]]["work_package"] == "work_root"
    select("JOIN", lambda c: c["operations"][1]["operation"] == "ROLE")
    # Consume the reserved worker turns before a membership exit (scripted, no model).
    from proworksim.software_organization_patch_v247 import (
        execute_operation,
        validate,
        candidate,
        op,
    )

    with w.store.lock():
        w.state = w.store.load()
        # Exercise an idle third member without a newly assigned role or turn.
        w.control()["priority"] = []
        w.control()["roles"] = {
            k: v for k, v in w.control()["roles"].items() if v[1] != "member_003"
        }
        w.store.save(w.state)
    select(
        "PAUSE",
        lambda c: any(
            x["operation"] == "PAUSE" and x["member"] == "member_003" for x in c["operations"]
        ),
    )
    assert snapshot(w)["members"]["member_003"] == "paused"
    select("RESUME")
    assert snapshot(w)["members"]["member_003"] == "live"
    select("SPLIT")
    select("DEPEND")
    leaves = [t for t, v in snapshot(w)["work"].items() if not v["children"]]
    select("INTEGRATE", evidence={"incident": {"task": leaves[0], "conflicts": True}})
    assert any(v[2] == "integrate" for v in snapshot(w)["roles"].values())
    return dict(
        scripted_composites=[
            "regression_contract",
            "JOIN",
            "PAUSE",
            "RESUME",
            "SPLIT",
            "DEPEND",
            "INTEGRATE",
        ],
        paid_calls=0,
    )


if __name__ == "__main__":
    import sys
    from tempfile import TemporaryDirectory

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from check_membership_v247 import exercise

    result = run()
    with TemporaryDirectory() as tmp:
        result.update(exercise(Path(tmp), graph_control=sdk_control))
    print(json.dumps(result))
