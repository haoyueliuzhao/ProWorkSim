"""Exercise dispatch and exact public-test evidence through the managed SDK and real CPU pytest."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from jsonschema import ValidationError
from proworksim import software_osa_primary_v256_6 as policy
from proworksim.software_organization_intent_v248_6 import compile_intent

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_membership_v247 import exercise
from run_dynamic_panel_v248 import Signals

ISSUE = "### Actual behavior\n1\n### Input\nvalue\n### Expected output\n2"
OWNER = "member_001"


def rejected(fn):
    try:
        fn()
    except (ValueError, ValidationError) as exc:
        return str(exc).splitlines()[0]
    raise AssertionError("Expected rejection")


def controls(*, later_version=False):
    queued = {}
    received = []

    def worker(actor, wire):
        if actor not in queued:
            return "read_file", {"path": "sample.py"}
        tool, args, check_order = queued.pop(actor)
        if check_order:
            text = json.dumps(wire["messages"])
            assert policy.TAG in text and "awaiting_same_input_test" in text
            assert "auxiliary private garbage" not in text
            received.append(actor)
        return tool, args

    def graph(w, rt, root):
        ob = policy.Observer(None, "coverage", 5)
        requirements = {"requirements": [{"id": "behavior", "exact_public_quote": ISSUE}]}
        ob.attach(w, rt, requirements, root, Signals(), {"problem_statement": ISSUE})
        history = json.loads((ROOT / "artifacts/osa-verification-v256-5/results.json").read_text())
        template = next(z["answer"] for rows in history.values() for z in rows["B"] if z["valid"])
        sdk, observations, rejected_controls = [], {}, {}

        def step(actor, tool, args, ordered=False):
            queued[actor] = (tool, args, ordered)
            for _ in range(12):
                rt.select_next()
                event = rt.step()
                ob.track_product(event)
                if event["worker_id"] == actor:
                    assert actor not in queued and event["decision"]["action"] == tool, event
                    assert event["response"]["ok"], event["response"]
                    return event
            raise AssertionError("Worker did not receive a turn")

        def bind(seq, input_text="value", expected="2"):
            return step(
                OWNER,
                "record_public_check",
                dict(
                    requirement_id="behavior",
                    test_sequence=seq,
                    check_path="test_sample.py",
                    public_input=input_text,
                    expected_result=expected,
                ),
            )

        def send(action, tool, issue_key, extra):
            state = policy.public_state(w, rt, {"coverage": ob.envelope(issue_key)}, "O-DYNAMIC")
            target = next(
                t
                for t, v in policy.paired.original.targets(state).items()
                if v["requirement"] == "behavior"
            )
            key = (
                action
                if action != "CHANGE"
                else next(
                    k
                    for k, c in state["candidates"].items()
                    if any(o.get("role") == "independent_test_designer" for o in c["operations"])
                )
            )
            choice, _ = next(
                (k, v)
                for k, v in policy.preflight.prior.options(state).items()
                if v == (key, target, OWNER)
            )
            actor = state["candidates"].get(key, {}).get("producer", OWNER)
            a = deepcopy(template)
            a["choice"] = choice
            a["assessment"]["evidence_refs"] = ["coverage"]
            p = a["work_plan"]
            p.pop("checks", None)
            p.update(
                first_tool=tool,
                first_action="Run the owned public test"
                if tool == "run_tests"
                else "Read sample.py",
                competing_behavior="1",
                primary_check=dict(
                    input="value",
                    source="@expected:L5",
                    expected="2",
                    method="Compare the value exported by sample.py to the bound public expected literal.",
                ),
                additional_checks=extra,
            )
            if not sdk:
                for name, change in [
                    ("reported_value", dict(expected="1")),
                    ("unknown_source", dict(source="@expected:L999")),
                    ("absent_method", dict(method="2")),
                ]:
                    wrong = deepcopy(a)
                    wrong["work_plan"]["primary_check"].update(change)
                    if name == "reported_value":
                        wrong["work_plan"]["competing_behavior"] = (
                            "The old version exports the default."
                        )
                    rejected_controls[name] = rejected(lambda: policy.apply(w, rt, state, wrong))
                assert not ob.orders
            if action == "CHANGE":
                wrong = deepcopy(a)
                wrong["work_plan"]["first_tool"] = "begin_work"
                rejected_controls["scope_permission"] = rejected(
                    lambda: policy.apply(w, rt, state, wrong)
                )
            normalized, contract = policy.prepare(state, a)
            assert len(contract["deferred"]) == len(extra)
            compile_intent(state, policy.preflight.intent(state, normalized))
            count = len(ob.orders)
            rec = policy.apply(w, rt, state, a)
            assert rec == policy.apply(w, rt, state, a) and len(ob.orders) == count + 1
            pid = next(reversed(ob.orders))
            event = step(actor, tool, {} if tool == "run_tests" else {"path": "sample.py"}, True)
            sdk.append(
                {
                    "choice": action,
                    "actor": actor,
                    "tool": tool,
                    "command": event["response"]["command_id"],
                    "deferred": len(contract["deferred"]),
                }
            )
            return pid

        old = send(
            "KEEP",
            "run_tests",
            "initial",
            [{"input": "auxiliary private garbage", "source": "wrong"}],
        )
        seq = next(
            e["sequence"] for e in reversed(w.state["software_events"]) if e["kind"] == "test"
        )
        bind(seq)
        observations["reported_bug"] = ob.evidence(old)
        assert observations["reported_bug"]["status"] == "bound_test_did_not_pass"
        step(OWNER, "begin_work", {"task_id": "work_root"})
        step(OWNER, "write_file", {"path": "sample.py", "text": "value = 2\n"})
        new = send("ABSTAIN", "run_tests", "changed", [])
        new_seq = next(
            e["sequence"] for e in reversed(w.state["software_events"]) if e["kind"] == "test"
        )
        bind(seq)
        observations["old_test_on_new_order"] = ob.evidence(new)
        bind(new_seq, "another input")
        observations["wrong_input"] = ob.evidence(new)
        bind(new_seq, expected="1")
        observations["wrong_expectation"] = ob.evidence(new)
        assert all(
            observations[k]["status"] == "awaiting_matching_binding"
            for k in ("old_test_on_new_order", "wrong_input", "wrong_expectation")
        )
        if later_version:
            step(OWNER, "write_file", {"path": "sample.py", "text": "value = 3\n"})
            step(OWNER, "run_tests", {})
            alien = next(e for e in reversed(w.state["software_events"]) if e["kind"] == "test")
            assert (
                alien["sequence"] > new_seq
                and alien["source_reference"] != ob.orders[new][2]["version"]
            )
            assert alien["passed"] is False
            bind(alien["sequence"])
            observations["later_execution_on_different_version"] = {
                **ob.evidence(new),
                "actual_test_sequence": alien["sequence"],
                "actual_version": alien["source_reference"],
                "target_version": ob.orders[new][2]["version"],
            }
            assert (
                observations["later_execution_on_different_version"]["status"]
                == "awaiting_matching_binding"
            )
        bind(new_seq)
        observations["corrected_candidate"] = ob.evidence(new)
        assert (
            observations["corrected_candidate"]["status"]
            == "executed_public_literal_assertion_passed"
        ), observations
        send("CHANGE", "read_file", "handoff", [])
        assert len(received) == 3
        assert not policy.exact_assertion(
            "def test_a():\n    assert value == 1", "test_a", "value", policy.literal("2")
        )
        assert not policy.paired_public_input(ISSUE, "@expected:L5", "some_other_input")
        return dict(
            sdk=sdk, observations=observations, rejected_controls=rejected_controls, paid_calls=0
        )

    with TemporaryDirectory() as tmp:
        return exercise(Path(tmp), graph_control=graph, scripted_action=worker)


if __name__ == "__main__":
    later = "--later-version" in sys.argv
    data = controls(later_version=later)
    out = ROOT / "artifacts/osa-verification-v256-6"
    out.mkdir(exist_ok=True)
    (out / ("receipt-scope-controls.json" if later else "regression.json")).write_text(
        json.dumps(data, indent=2) + "\n"
    )
    print(data["observations"])
