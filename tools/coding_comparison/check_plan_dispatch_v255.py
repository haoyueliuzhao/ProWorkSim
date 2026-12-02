"""Observe actual SDK selection, worker-visible instruction, tool dispatch and world receipt."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys, json

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_membership_v247 import exercise
from run_dynamic_panel_v248 import Signals
from proworksim import software_osa_verification_v255 as policy


def run(
    revision=False, bound=False, paired_checks=False, section_refs=False, displayed_source=False
):
    from proworksim import software_osa_verification_v255_1 as updated

    implementation = updated if revision else policy
    if bound or paired_checks:
        from proworksim import software_osa_bound_choice_v255_2 as implementation

        bound_options = implementation.options
    if paired_checks:
        from proworksim import software_osa_verification_v255_4 as implementation
    if section_refs:
        from proworksim import software_osa_reference_v255_5 as implementation
    if displayed_source:
        from proworksim import software_osa_source_binding_v255_5_1 as implementation
    calls = []

    def worker(m, wire):
        text = json.dumps(wire["messages"])
        assert (
            "Verification work order" in text
            and "sample.py" in text
            and "unexpected_exception" in text
        )
        if paired_checks:
            assert all(
                field in text
                for field in (
                    "public_source",
                    "independent_method",
                    "before_comparison",
                    "Verification report for",
                )
            )
        calls.append(m)
        return "read_file", {"path": "sample.py"}

    def check(w, rt, root):
        ob = implementation.Observer(None, "coverage", 5)
        ob.attach(
            w,
            rt,
            {"requirements": [{"id": "behavior", "exact_public_quote": "Read sample.py"}]},
            root,
            Signals(),
            {
                "problem_statement": "### Expected behavior\nRead sample.py"
                if section_refs
                else "Read sample.py"
            },
        )
        rows = []
        for n, choice in enumerate(("KEEP", "ABSTAIN", "CHANGE")):
            st = policy.public_state(
                w, rt, {"coverage": ob.envelope("control" + str(n))}, "O-DYNAMIC"
            )
            # Real independent decision identities at different observed opportunities.
            if choice == "CHANGE":
                key, c = next(
                    (k, c)
                    for k, c in st["candidates"].items()
                    if c["operations"][0]["operation"] == "ROLE"
                )
            else:
                key, c = choice, None
            target = next(iter(policy.targets(st)))
            t = policy.targets(st)[target]
            plan = dict(
                target=target,
                first_actor=c["producer"] if c else t["owner"],
                first_tool="read_file",
                first_action="Read sample.py for behavior",
                public_input="sample.py",
                expected_result="sample.py is readable",
                competing_behavior="missing path",
                outcome_actions={k: "Record " + k for k in policy.OUTCOMES},
                expected_artifact="version-bound file evidence",
                recipient=c["consumer"] if c else t["owner"],
                reevaluate_when="file receipt",
            )
            args = dict(
                choice=key,
                reason="Inspect a scoped source",
                assessment=dict(
                    anomaly_type="UNKNOWN",
                    current_organization_blocker="missing evidence",
                    evidence_refs=["coverage"],
                ),
                reevaluation=dict(trigger="file read", required_evidence=["source version"]),
                coordination_cost=dict(
                    estimated_input_tokens=10, estimated_output_tokens=5, reason="one check"
                ),
                work_plan=plan,
            )
            actor = plan["first_actor"]
            if bound or paired_checks:
                binding = (key, plan.pop("target"), plan.pop("recipient"))
                args["choice"] = next(k for k, v in bound_options(st).items() if v == binding)
            if revision or bound or paired_checks:
                del plan["first_actor"]
            if paired_checks:
                for field in ("public_input", "expected_result", "expected_artifact"):
                    del plan[field]
                plan["checks"] = [
                    dict(input="sample.py", basis="issue", reference="Read sample.py"),
                    dict(
                        input="control copy",
                        basis="derive",
                        reference="Compare bytes with the original sample.py",
                    ),
                ]
                if section_refs:
                    for row in plan["checks"]:
                        del row["basis"]
                    plan["checks"][0]["reference"] = "@expected:L1"
                    if displayed_source:
                        plan["checks"][0]["reference"] = "@expected:L1 [work_root] (Read sample.py)"
            r = implementation.apply(w, rt, st, args)
            assert implementation.apply(w, rt, st, args) == r
            rt.select_next()
            outcome = rt.step()
            assert (
                "decision" in outcome
                and outcome["worker_id"] == calls[-1] == actor
                and outcome["decision"]["action"] == "read_file"
                and outcome["response"]["ok"]
            ), outcome
            ob.track_product(outcome)
            rows.append(
                dict(choice=choice, actor=calls[-1], receipt=outcome["response"]["command_id"])
            )
        assert len(calls) == 3 and not ob.pending_plans
        return rows

    with TemporaryDirectory() as tmp:
        rows = exercise(Path(tmp), graph_control=check, scripted_action=worker)
    if paired_checks:
        return rows
    print(rows)
    name = "sdk-dispatch-revision.json" if revision else "sdk-dispatch.json"
    version = "osa-verification-v256-1" if bound else "osa-verification-v256"
    if bound:
        name = "sdk-dispatch-bound.json"
    (HERE.parents[1] / "artifacts" / version / name).write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    run("--revision" in sys.argv, "--bound" in sys.argv)
