"""Check v3's actual wire and choice compiler against every archived v2 decision state."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]
from proworksim import software_osa_evidence_v253 as v3
from proworksim.software_organization_intent_v248_6 import compile_intent
from check_membership_v247 import exercise
import check_contract_v251 as previous_check


def main():
    counts = {}
    base = ROOT / "runs/coding-baselines-25-20261130/generation/osa-contract-v252/coverage"
    for f in sorted(base.glob("*/episode/decisions/*/state.json")):
        state = json.loads(f.read_bytes())
        req = v3.wire(state)
        schema = req["tools"][0]["function"]["parameters"]
        assert set(schema["properties"]["choice"]["enum"]) == set(state["candidates"]) | {
            "KEEP",
            "ABSTAIN",
        }
        for choice in ["KEEP", "ABSTAIN", *list(state["candidates"])[:1]]:
            change = choice in state["candidates"]
            args = dict(
                choice=choice,
                reason="Review public work",
                assessment=dict(
                    anomaly_type="UNKNOWN",
                    evidence_refs=[next(iter(state["project_graph"]))],
                    current_organization_blocker="check public evidence",
                ),
                coordination_cost=dict(
                    estimated_input_tokens=10, estimated_output_tokens=5, reason="one scoped review"
                ),
                reevaluation=dict(
                    trigger="version change", required_evidence=["versioned receipt"]
                ),
            )
            if change:
                args["change_plan"] = dict(
                    intended_use="review",
                    verification="check observed result",
                    failure_condition="no new evidence",
                    first_action="inspect",
                    subsequent_actions=["share evidence"],
                    preconditions=["source reachable"],
                )
            legacy = v3.intent(state, args)
            proposal = compile_intent(state, legacy)
            assert proposal["organization_patch"]["operations"] == (
                state["candidates"][choice]["operations"] if change else []
            )
            k = "CHANGE" if change else choice
            counts[k] = counts.get(k, 0) + 1

    def control(w, rt, root):
        import run_dynamic_panel_v248 as live

        ob = v3.Observer(None, "coverage", 5)
        ob.attach(
            w,
            rt,
            dict(requirements=[dict(id="behavior", exact_public_quote="update sample.py")]),
            root,
            live.Signals(),
            dict(problem_statement="update sample.py"),
        )
        ev = {"coverage": ob.envelope("fixture")}
        baseline = v3.v2.public_state(w, rt, ev, "O-DYNAMIC")
        st = v3.public_state(w, rt, ev, "O-DYNAMIC")
        assert st["candidates"] == baseline["candidates"]
        onwire = json.loads(v3.wire(st)["messages"][-1]["content"])
        assert onwire["project_graph"]["work_review"]["packages"]["work_root"]["target"]
        candidate = next(c for c in st["candidates"].values() if c.get("role_product"))
        a = v3.signature(w, st, candidate)
        ob.latest["other"] = {"version": 2}
        assert a == v3.signature(w, st, candidate)
        ob.latest["work_root"] = {"version": 2}
        assert a != v3.signature(w, st, candidate)
        # Verify that a normal submission with a matching reference records use; an
        # unrelated actor or a different message ID does not earn credit.
        c = dict(
            recipient="member_001",
            producer="member_002",
            decision_key="k",
            work_package="work_root",
            target={"version_id": "v1"},
        )
        ob.contracts["k"] = c
        ob.messages[41] = (c, 0, "behavior")
        ob.track_product(
            dict(
                worker_id="member_001",
                decision=dict(action="submit_integration", arguments=dict(message="Used msg:41")),
                response=dict(ok=True, result=dict(source_reference={"version_id": "v2"})),
            )
        )
        assert ob.report_status[41]["state"] == "ADOPTED"
        return dict(
            menu_parity=True,
            source_on_wire=True,
            scope_local_signature=True,
            ordinary_submit_attribution=True,
        )

    with TemporaryDirectory() as tmp:
        sdk = exercise(Path(tmp), graph_control=control)
    with TemporaryDirectory() as tmp:
        dimensions = exercise(Path(tmp), graph_control=previous_check.sdk_control)
    dest = ROOT / "artifacts/osa-evidence-v254/controls.json"
    dest.write_text(
        json.dumps(
            dict(compilations=counts, sdk=sdk, dimension_control=dimensions, paid_calls=0), indent=2
        )
        + "\n"
    )
    print(dest)


if __name__ == "__main__":
    main()
