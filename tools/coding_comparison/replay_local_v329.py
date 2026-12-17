"""Historical public snapshots and prospective staffing controls, no model or grades."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v323 import configure
from proworksim import software_team_v329 as v


def replay():
    run = configure("v330")
    trials = 0
    for row in run.ROWS.values():
        pk = run.b.packet(row)
        assert pk["candidate_member"]["eligible"]
        wire = run.b.start_wire(pk)
        assert wire["max_tokens"] == 4096 and "member_004" in str(wire)
        for n in range(3):
            plan = v.construct(
                pk,
                run.b.r.base.graph(pk),
                dict(
                    duty="independent_diagnosis",
                    scope="both",
                    first=v.A,
                    additional=[
                        dict(role="entrypoint_reviewer", package="lead"),
                        dict(role="regression_auditor", package="lead"),
                    ][:n],
                ),
            )
            restored, ops = v.opening.compile_plan(pk, plan)
            assert len(restored["members"]) == n + 2
            assert sum(x["operation"] == "JOIN" for x in ops) == n
            trials += 1
    paths = sorted(
        (run.local.ROOT / "runs/local-v327/generation/Q-D").glob("*/episode/decisions/*/state.json")
    )
    assert len(paths) == 47
    totals = []
    for p in paths:
        s = run.old.read(p)
        a = v.Strategy(True)
        a.public = s["project_graph"].get("public_expectations")
        trigger = s["project_graph"].get("trigger") or {}
        claims = [
            r for r in trigger.get("coordination", {}).get("latest", []) if r.get("kind") == "claim"
        ]
        audit = dict(
            tests={},
            private="do_not_copy",
            organization_findings=[
                dict(
                    producer=r["producer"],
                    hypothesis=str(r.get("hypothesis")),
                    sequence=i,
                    status="member_claim",
                )
                for i, r in enumerate(claims)
            ],
        )
        a.world = SimpleNamespace(
            audit_state=lambda: audit,
            _software=lambda: dict(patches={}),
            _bundle=lambda actor: (None, None, dict(included_patch_ids=[])),
            handoff_runtime=None,
            org_current_identity=lambda actor: dict(source_reference={}),
        )
        sent = []

        def ask(wire, phase):
            data = json.loads(wire["messages"][-1]["content"])
            assert set(data["mismatch_questions"]) == set(v.AXES)
            frame = data["decision_state"]
            assert len(frame) == 5 and "do_not_copy" not in str(wire)
            assert len(frame["independent_evidence"]["findings"]) == min(8, len(claims))
            sent.append(v.identity(frame))
            props = wire["tools"][0]["function"]["parameters"]["properties"]
            answer = dict(choice="KEEP", gap="adequate", review=props["review"]["enum"][0])
            return dict(
                choices=[
                    dict(
                        message=dict(
                            tool_calls=[
                                dict(
                                    function=dict(name="organization", arguments=json.dumps(answer))
                                )
                            ]
                        )
                    )
                ]
            )

        answer, trace = a.assess(s, ask)
        assert answer["choice"] in ("KEEP", "NO_FEASIBLE_CHANGE"), trace
        totals.append(
            dict(
                snapshot=str(p.relative_to(run.local.ROOT)),
                frame=sent,
                prior_claims=len(claims),
                control=answer["choice"],
            )
        )
    out = dict(
        note="Historical state only. Public claims where retained. No reconstructed private histories, new model, test results or inference of adoption. KEEP is scripted.",
        staffing_compilations=trials,
        states=len(paths),
        frames=sum(bool(t["frame"]) for t in totals),
        with_claims=sum(bool(t["frame"] and t["prior_claims"]) for t in totals),
        rows=totals,
    )
    print({k: v for k, v in out.items() if k != "rows"})
    assert out["frames"]
    run.local.dump(run.ART / "replay.json", out)


if __name__ == "__main__":
    replay()
