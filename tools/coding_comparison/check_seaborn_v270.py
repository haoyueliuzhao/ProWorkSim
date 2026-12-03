"""Preflight the revised OSA controls on sealed Seaborn inputs without any model or scoring calls."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from audit_seaborn_v269 import EP, A, B, SPEC, readonly_world, read, CASE
from run_seaborn_v270 import ART, prior, base
from run_managed_coding import ComparedActor, runtime
from proworksim import software_public_regressions as regressions
from proworksim import (
    software_assignment_policy as policy,
    software_work_scope as scope,
    software_work_notices as notices,
)
from proworksim.software_osa_events_v264 import Events
from proworksim.software_context_builder_v230 import object_text
from proworksim.tool_outcomes import ToolRejection
from audit_gap3_trajectories_v267 import transactions
import check_osa_coordination_v268 as fixture
from proworksim import software_assignment_contract as contract
from proworksim.software_fixed_organization_clone_v131 import clone_function


def sdk_scope(folder):
    queue = {}

    def scripted(actor, wire):
        return queue.pop(actor, ("list_files", {}))

    def scene(w, rt, out):
        w.freeze_worker_graph()
        observer = fixture.managed.Observer(None, "coverage", "O2")
        observer.attach(
            w,
            rt,
            dict(
                stratum="normal",
                requirements=[dict(id="behavior", exact_public_quote="assert value == 2")],
            ),
            out,
            fixture.managed.runtime.first.Signals(),
            dict(
                instance_id="fixture", base_commit="fixture", problem_statement="assert value == 2"
            ),
        )

        def step(actor, tool, **args):
            queue[actor] = (tool, args)
            for _ in range(12):
                rt.select_next()
                outcome = rt.step()
                if outcome["worker_id"] == actor:
                    assert outcome["decision"]["action"] == tool and outcome["response"]["ok"], (
                        outcome.get("response")
                    )
                    return outcome
            raise AssertionError(actor)

        offered = step(
            B,
            "send_message",
            recipient=A,
            task_id="root_goal",
            body="I take the public test package only —\n- test_sample.py: exercise the sample.",
        )
        request = offered["response"]["result"]["strategy_request"]
        assert request["owner_confirmation_required"] and not w._editable_packages(B)
        accepted = step(
            A,
            "send_message",
            recipient=B,
            task_id="root_goal",
            body="Accepted. I own sample.py; you own test_sample.py only.",
        )
        req = accepted["response"]["result"]["strategy_request"]
        assert req["id"] == request["id"] and not req["owner_confirmation_required"]
        state = policy.public_state(
            w, rt, observer.fold(Events().observe(4, accepted)), "O-DYNAMIC"
        )
        choice = next(
            k
            for k, c in state["candidates"].items()
            if c["operations"][0]["operation"] == "SCOPE_WORK"
        )
        assert (
            policy.apply(w, rt, state, fixture.decision("Author the test.", choice))["status"]
            == "CHANGE"
        )
        source = w._bundle(B)[2]["files"]["test_sample.py"]
        step(B, "write_file", path="test_sample.py", text=source + "\n# scoped test contribution\n")
        return dict(
            recognition_before_owner=True,
            confirmation_same_request=True,
            partner_edit_executed=True,
        )

    exercise = clone_function(
        fixture.fixture.exercise, {**vars(fixture.fixture), "install": contract.install}
    )
    return exercise(
        folder, graph_control=scene, scripted_action=scripted, execution_factory=contract.Execution
    )


def public_control():
    w = readonly_world()
    rpc = EP / "public-test-rpc/test-0001"
    req, original = read(rpc / "request.json"), read(rpc / "response.json")
    bundle = w._bundle(A, reference=req["source_reference"])[2]
    with TemporaryDirectory(
        dir=prior.GEN / "scratch", prefix="public-differential-control-"
    ) as tmp:
        folder = Path(tmp) / "candidate"
        actor = ComparedActor(SPEC, folder)
        try:
            actor.start()
            dl = runtime.first.M.DispatchDeadline(soft_seconds=600, hard_seconds=660)
            actor.bind_deadline(dl)
            actor.world = SimpleNamespace(scheduled_member=A, live_members=lambda: (A, B))
            result = actor.test(
                files=bundle["files"],
                entry_metadata=bundle["entry_metadata"],
                request={**req, "hard_deadline_monotonic": dl.hard_at},
            )
            ex = result["execution"]
            comp = result["baseline_comparison"]
            assert (
                ex["counts"] == original["execution"]["counts"]
                and ex["argv"] == original["execution"]["argv"]
            )
            assert (
                ex["input_tree_sha256"] == CASE["endpoints"]["code"]["tree"]
                and comp["status"] == "compared"
            ), comp
            assert Counter(comp["failures"].values()) == {"regression": 63, "also_on_baseline": 74}
            side = folder / "baseline-comparisons" / comp["comparison_id"] / "actor"
            assert read(side / "cleanup.json")["owned_actor_removed"]
        finally:
            actor.close()
        assert read(folder / "cleanup.json")["owned_actor_removed"]
    base.save(
        ART / "public-control.json",
        dict(
            model_calls=0,
            comparison=comp,
            candidate_counts=ex["counts"],
            candidate_stdout=ex["stdout_sha256"],
            candidate_observer=ex["test_evidence"]["observer_sha256"],
            argv=ex["argv"],
            image=SPEC["image_name"],
            control_and_candidate_actors_removed=True,
        ),
    )


def review_control(state, frames):
    def body(d):
        return {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "activate_organization",
                                    "arguments": json.dumps(d),
                                }
                            }
                        ]
                    }
                }
            ]
        }

    original = read(base.ROOT / frames["draft"]["response_file"])
    invalid = read(base.ROOT / frames["targeted_repair"]["response_file"])
    draft = frames["draft"]["reply"]
    approve = body({"verdict": "APPROVE", "findings": []})
    finding = {"field": "product.expected", "reason": "Specify the observable for the receiver."}
    revise = body({"verdict": "REVISE", "findings": [finding]})
    product = {
        **draft["product"],
        "expected": draft["product"]["expected"] + " The named public counterexample must pass.",
    }
    cases = {
        "approved": (approve, None, None, "CHANGE"),
        "contradictory_verdict": (
            body({"verdict": "APPROVE", "findings": [finding]}),
            None,
            None,
            "ABSTAIN",
        ),
        "text_only": (revise, invalid, None, "ABSTAIN"),
        "empty_edit": (revise, body({}), None, "ABSTAIN"),
        "unchanged": (revise, body({"product": draft["product"]}), None, "ABSTAIN"),
        "explicit_abstention": (revise, body({"choice": "ABSTAIN"}), None, "ABSTAIN"),
        "repaired_and_reviewed": (revise, body({"product": product}), approve, "CHANGE"),
        "still_contested": (revise, body({"product": product}), revise, "ABSTAIN"),
    }
    results = {}
    for name, (crit, repair, second, expected) in cases.items():
        calls = []

        def ask(wire, phase):
            calls.append(phase)
            response = {
                "draft": original,
                "critic": crit,
                "targeted_repair": repair,
                "repair_review": second,
            }[phase]
            assert response
            return response

        decision, trace = policy.assess(state, ask)
        result = "CHANGE" if decision["choice"] in state["candidates"] else decision["choice"]
        assert result == expected, (name, trace)
        if name in {"text_only", "empty_edit", "unchanged", "still_contested"}:
            assert trace[-1]["unresolved"] and trace[-1]["phase"] == "controller_abstention"
        results[name] = {
            "phases": calls,
            "outcome": result,
            "fallback": trace[-1].get("reason_stage"),
        }
    return results


def replay():
    control = read(ART / "public-control.json")
    w = readonly_world()
    outcomes = read(EP / "boundary.json")["outcomes"]
    _, workers, osa, _, _ = transactions(EP, outcomes)
    event = w.state["software_events"][60]
    event["public_execution"]["baseline_comparison"] = control["comparison"]
    w.restore_evidence()
    tests = w.audit_state()["tests"]
    red, green = tests["61"], tests["63"]
    summary = red["public_failure_summary"]
    assert (
        summary["counts"] == {"regression": 63, "also_on_baseline": 74}
        and summary["open_count"] == 63
    )
    assert len(summary["groups"]) == 2 and summary["groups"][0]["exception"] == "KeyError"
    report = w._software()["test_reports"][red["test_id"]]
    private = regressions.owner_feedback(report, summary)
    for g, loc in zip(summary["groups"], private["detail_pages"], strict=True):
        assert g["detail"] in report["pages"][loc["page_index"]]["text"] or (
            json.dumps(g["detail"], ensure_ascii=False)[1:-1] in report["body"]
        )
    assert len({x["cursor"] for x in private["detail_pages"]}) == 2
    # Preserve the archived current tree in memory; alter only the available receipt order.
    order_controls = {}
    for order in (["61", "63"], ["63", "61"]):
        w.audit_state()["tests"] = {s: tests[s] for s in order}
        view = w.final_validation(A)
        assert view["exact_final_test"] is None and view["stage"] == "PUBLIC_FAILURES_NEED_REVIEW"
        try:
            w._fresh_test(A, w.org_current_identity(A), ["work_root"], must_pass=True)
        except ToolRejection as err:
            assert "outstanding named" in str(err)
        else:
            raise AssertionError("A narrow green closed a confirmed regression")
        order_controls[",".join(order)] = view["public_failure_summary"]["counts"]
    w.audit_state()["tests"] = {"61": red, "63": green}
    blocked_group = summary["groups"][0]["id"]
    try:
        w._explain_failures(
            A,
            "submit_integration",
            {
                "message": "offline control",
                "failure_disposition": {
                    "groups": [blocked_group],
                    "reason": "A narrower suite passed.",
                    "evidence_sequence": 63,
                },
            },
            None,
        )
    except ToolRejection as exc:
        assert "same public requirement" in str(exc), str(exc)
    else:
        raise AssertionError("An unrelated green check waived confirmed regressions")
    w.presenting_material = {}
    workers_seen = {}
    for step, who in [(63, B), (64, A)]:
        frame = workers[step]
        meta = next(
            read(f)
            for f in (EP / "telemetry/worker").glob("*/manifest.json")
            if read(f).get("request_id") == frame["id"]
        )
        wire = deepcopy(frame["wire"])
        notices.present(w, who, wire, meta)
        data = object_text(wire["messages"][meta["snapshots"][-1]["index"]]["content"])
        assert data["final_candidate_test_failures"]["counts"] == summary["counts"]
        workers_seen[who] = [
            g["exception"] for g in data["final_candidate_test_failures"]["groups"]
        ]
    state = read(EP / "decisions/0065/state.json")
    state["project_graph"]["candidate_validation"] = w.final_validation(A)
    assert (
        json.loads(policy.wire(state)["messages"][-1]["content"])["project"][
            "candidate_validation"
        ]["public_failure_summary"]["counts"]
        == summary["counts"]
    )
    first = deepcopy(outcomes[61])
    first["response"]["result"]["versioned_test"] = red
    gate = Events()
    trigger = gate.observe(62, first, {"executed_public_nodes": {}})
    assert trigger["type"] == "regression" and trigger["target"] == summary["groups"][0]["node"]
    assert not gate.observe(63, first, {"executed_public_nodes": {}})
    # A later targeted pass clears just one named case, including on a descendant version.
    audit = deepcopy({k: w.audit_state()[k] for k in ("tests", "public_case_journals")})
    source = red["source_reference"]
    versions = {
        **w.state["artifacts"][source["object_id"]]["versions"],
        "later": {"logical_time": 10000},
    }
    copied = SimpleNamespace(
        audit_state=lambda: audit,
        state={"artifacts": {source["object_id"]: {"versions": versions}}},
        _tree_hash=lambda actor, target: "later-tree",
    )
    later = {**source, "version_id": "later"}
    pending = lambda: regressions.presentation(
        regressions.pending(copied, A, {"source_reference": later})
    )
    assert pending()["open_count"] == 63
    audit["tests"]["1000"] = {
        **green,
        "tree_hash": "later-tree",
        "source_reference": later,
        "test_sequence": 1000,
    }
    audit["public_case_journals"]["1000"] = {"failed": {}, "passed": [trigger["target"]]}
    assert pending()["open_count"] == 62
    audit["public_case_journals"]["1000"]["passed"] = [
        n for n, g in control["comparison"]["failures"].items() if g == "regression"
    ]
    assert pending()["open_count"] == 0 and pending()["counts"] == {"also_on_baseline": 74}
    w.audit_state()["tests"] = tests
    files = read(EP / "actor/initial-tree.json")["files"]
    expected = sorted(
        outcomes[57]["decision"]["arguments"]["organization_request"]["file_scope"]["paths"]
    )
    assert (
        sorted(scope.committed_files(outcomes[21]["decision"]["arguments"]["body"], files))
        == expected
    )
    assert scope.offered_files(outcomes[22]["decision"]["arguments"]["body"], expected, files) == (
        expected,
        True,
    )
    peer = w.org_current_identity(B)["source_reference"]["object_id"]
    w.state["artifacts"][peer]["current_version"] = "v2"
    w._operation_context = {"operation_id": "offline-handoff-replay"}
    response = w._request_link(A, "handoff_patch", outcomes[67]["decision"]["arguments"])
    assert response["artifact_already_integrated"] and not response["delivered"]
    gate = Events()
    fired = []
    for step in range(68, 80):
        actor = B if step % 2 else A
        outcome = {
            "worker_id": actor,
            "decision": {"action": "read_file", "arguments": {"path": "sample.py"}},
            "response": {"ok": True, "command_id": str(step), "result": {}},
        }
        sig = gate.observe(
            step,
            outcome,
            {"unmet_order": {"step": 67, "key": "work-order", "producer": B, "source": source}},
        )
        if sig:
            fired.append([step, sig["producer_turns"]])
    assert fired == [[79, 6]], fired
    return dict(
        model_calls=0,
        public_control_sha256=base.digest(ART / "public-control.json"),
        original_step62_trigger=trigger,
        worker_group_exposures=workers_seen,
        strategy_counts=summary["counts"],
        original_report_locators=private["detail_pages"],
        closure_checks=order_controls,
        descendant_before_after_one_after_all=[63, 62, 0],
        unrelated_green_cannot_waive_regressions=True,
        baseline_failures_excluded_from_blocking=74,
        natural_scope_confirmed=expected,
        duplicate_artifact_result=response,
        producer_stall=fired,
        review_receipts=review_control(read(EP / "decisions/0058/state.json"), osa[58]),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["public"]:
        public_control()
    elif sys.argv[1:] == ["replay"]:
        result = replay()
        with TemporaryDirectory(dir=prior.GEN / "scratch") as tmp:
            result["sdk_scoped_edit"] = sdk_scope(Path(tmp))
        base.save(ART / "replay-controls.json", result)
    else:
        raise ValueError("Expected public or replay")
