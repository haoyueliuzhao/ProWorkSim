"""Exercise the current organization entry points on a real SDK world with a scripted local model."""

from copy import deepcopy
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
import run_managed_coding as managed
import check_contract_v262 as historical
from proworksim import (
    software_assignment_contract as contract,
    software_assignment_policy as policy,
)
from proworksim import (
    software_initial_organization_v266 as initial,
    software_opening_planner as planner,
)
from proworksim.software_fixed_organization_clone_v131 import clone_function

ROOT = HERE.parents[1]
OUT = ROOT / "artifacts/osa-contract-v267"
A, B, _ = fixture.POOL


def run(root):
    scheduled = {}
    wires = {}

    def actor(who, wire):
        wires[who] = {t["function"]["name"]: t["function"]["parameters"] for t in wire["tools"]}
        return scheduled.pop(who, ("list_files", {}))

    def scene(w, rt, folder):
        def step(who, name, ok=True, **args):
            scheduled[who] = (name, args)
            for _ in range(16):
                rt.select_next()
                o = rt.step()
                if o["worker_id"] == who:
                    if not ok and o.get("status") == "model_format_feedback":
                        return dict(format=o.get("reason"))
                    assert (o.get("decision") or {}).get("action") == name, (
                        name,
                        o.get("status"),
                        o.get("reason"),
                    )
                    r = o["response"]
                    assert r["ok"] == ok, (name, r.get("error"))
                    return r.get("result") if ok else r["error"]
            raise AssertionError(("not scheduled", who))

        req = [
            dict(id="behavior", exact_public_quote="make value 2"),
            dict(id="regression", exact_public_quote="preserve behavior"),
        ]
        packet = dict(
            task="sdk-control",
            base_commit="fixture",
            issue="make value 2 and preserve behavior",
            code=[],
            relations=[],
            confirmed_prerequisites=[],
            obligations=req,
        )
        plan = initial.baseline(packet)
        plan["packages"][0]["collaborate"] = True
        public = dict(
            instance_id=packet["task"],
            base_commit=packet["base_commit"],
            problem_statement=packet["issue"],
        )
        setup = {"packet": packet, "graph": plan, "planning_tokens": 0}
        assert (
            planner.planning_debit(
                {**setup, "planning_tokens": 30, "requests": [{"tokens": 20}, {"tokens": 10}]}
            )
            == 30
        )
        obs = planner.opening_observer(managed.Observer, setup)(None, "coverage", "O2")
        risk = dict(
            kind="counterexample",
            requirement="behavior",
            quote="make value 2",
            input="value",
            expected="2",
        )
        obs.attach(
            w,
            rt,
            {"requirements": req, "stratum": "normal", "review_risks": [risk]},
            folder,
            managed.runtime.first.Signals(),
            public,
        )
        opening = json.loads((folder / "opening-contract.json").read_bytes())
        assert (
            opening["receipt"]["worker_opportunities"] == 0
            and opening["member_views"][A] != opening["member_views"][B]
        )
        step(B, "list_files")
        for name in ("read_file", "list_files"):
            assert "patch_id" not in wires[B][name]["properties"]
        rejected = step(B, "read_file", ok=False, path="sample.py", patch_id="workspace-not-patch")
        assert "inaccessible_source" in str(rejected)
        old = step(B, "run_tests")["versioned_test"]["test_sequence"]
        state = policy.public_state(w, rt, {"coverage": obs.envelope("control")}, "O-FIXED")
        ops = [
            policy.graph.op("ROLE", member=B, task="work_root", role="diagnose"),
            policy.graph.op("LINK", member=B, peer=A, task="work_root"),
            policy.graph.op("TURN", member=B),
        ]
        c = policy.graph.candidate(ops, B, A, "distinct public diagnosis")
        key = policy.graph.sha(ops)[:16]
        state["candidates"][key] = c
        d = dict(
            assessment=dict(
                event="public evidence gap",
                evidence=[next(iter(state["project_graph"]))],
                confidence="high",
            ),
            current_path=dict(
                actor=A,
                next_action="inspect sample",
                obligation="behavior",
                blocker="independent diagnosis absent",
            ),
            choice=key,
            comparison="partner can locate the missing check",
            reevaluate=dict(trigger="evidence", evidence="addressed finding"),
            product=dict(
                kind="diagnosis",
                new_finding="locate public behavior",
                receiver=A,
                first_tool="locate_work",
                use_if="owner can use named paths",
                source="behavior",
                verification_input="value",
                expected="2",
                independent_basis="public fixture",
                exit_when="finding delivered",
            ),
            cost=dict(input_tokens=120, output_tokens=20, reason="one diagnostic"),
        )
        policy.checked(state, d)
        failures = {}
        for flag in ("write_without_authority", "unopened_review", "insufficient_budget"):
            src, answer = deepcopy(state), deepcopy(d)
            if flag == "insufficient_budget":
                src["resources"]["available_tokens"] = 1
            else:
                answer["product"]["first_tool"] = (
                    "write_file" if flag == "write_without_authority" else "run_patch_review_tests"
                )
            try:
                policy.checked(src, answer)
            except ValueError as err:
                failures[flag] = str(err)
            else:
                raise AssertionError(flag)
        rec = policy.apply(w, rt, state, d)
        assert rec["status"] == "CHANGE"
        order = state["decision_key"]
        cutoff = w.audit_state()["patch_journal"][order]["after_sequence"]
        step(B, "locate_work", query="sample value", task_id="work_root")
        step(B, "dynamic_status")
        chosen = next(
            choice for choice in contract.assignment_choices(w, B) if choice["order"] == order
        )
        seq = chosen["new"][0]
        assert w.state["software_events"][seq - 1]["kind"].endswith(":located")
        product = dict(
            assignment_id=order,
            work_package_id="work_root",
            requirement_id="behavior",
            source_version=chosen["source"],
            new_evidence_sequences=[seq],
            background_evidence_sequences=[old],
        )
        args = dict(
            recipient=A,
            body="The public result names sample.py and its check.",
            work_product=product,
        )
        validator = Draft202012Validator(wires[B]["send_message"])
        assert validator.is_valid(args), list(validator.iter_errors(args))
        for name, val in (
            ("requirement_id", "R1 with explanation"),
            ("work_package_id", "root_goal"),
            ("new_evidence_sequences", [old]),
        ):
            bad = {**args, "work_product": {**product, name: val}}
            assert not validator.is_valid(bad)
            step(B, "send_message", ok=False, **bad)
        result = step(B, "send_message", **args)
        pid = result["work_product_id"]
        step(A, "replace_file", path="sample.py", old="value = 1", new="value = 2")
        event = next(
            e
            for e in reversed(w.state["software_events"])
            if e["actor_id"] == A and e["kind"] == "edit"
        )
        step(
            A,
            "send_message",
            recipient=B,
            task_id="work_root",
            body="Used the reported path to change the value.",
            adoption={"product": pid, "action_sequence": event["sequence"]},
        )
        assert policy.apply(w, rt, state, d) == rec
        assert w.audit_state()["patch_journal"][order]["after_sequence"] == cutoff
        final = w.assignment_ledger()
        a = final[0]["artifacts"][0]
        assert (
            a["adoptions"]
            and not a["verification_ids"]
            and a["background_evidence_sequences"] == [old]
        )
        assert a["new_evidence_sequences"] == [seq] and a["classes"] == ["evidence"]
        test = step(A, "run_tests")["versioned_test"]
        step(
            A,
            "record_public_check",
            requirement_id="behavior",
            expected_result="2",
            public_input="sample.value",
            test_sequence=test["test_sequence"],
        )
        assert not w.assignment_ledger()[0]["artifacts"][0]["verification_ids"]
        step(
            A,
            "record_public_check",
            requirement_id="behavior",
            expected_result="2",
            public_input="value",
            test_sequence=test["test_sequence"],
        )
        final = w.assignment_ledger()
        assert final[0]["artifacts"][0]["verification_basis"] == {
            test["test_sequence"]: "tested_receiver_adoption_version"
        }
        return dict(
            opening_version=opening["receipt"]["native_version"],
            first_action_version=rec["version_after"],
            preflight_rejections=failures,
            new_evidence_kind=w.state["software_events"][seq - 1]["kind"],
            wrong_parameters_blocked=[
                "unknown_patch",
                "wrong_requirement",
                "wrong_package",
                "historical_as_new",
            ],
            assignment_cutoff_preserved_on_replay=True,
            ledger=final,
        )

    return clone_function(fixture.exercise, {**vars(fixture), "install": managed.workflow.install})(
        root,
        graph_control=scene,
        scripted_action=actor,
        execution_factory=managed.workflow.Execution,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        results = run(Path(tmp))
    from types import SimpleNamespace

    native = SimpleNamespace(
        **{**vars(contract.core), "install": contract.install, "Execution": contract.Execution}
    )
    with TemporaryDirectory() as tmp:
        final = clone_function(historical.scenario, {**vars(historical), "core": native})(
            Path(tmp), "final-integration"
        )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sdk-control.json").write_text(
        json.dumps(
            dict(
                provider_calls=0,
                control=results,
                final_integration=dict(
                    submitted=final["passed"],
                    last_action=final["steps"][-1],
                    steps=[s["tool"] for s in final["steps"]],
                ),
            ),
            indent=2,
        )
        + "\n"
    )
    print("SDK assignment control passed")
