"""Verify the released pilot's opening and first member action with the native SDK and no provider calls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_adaptation_pilot_v279 as pilot
import check_membership_v247 as fixture
from run_dynamic_panel_v248 import Signals
from proworksim.software_graph_execution_v230 import CALL_BOUND


def check(w, rt, root):
    rows = [dict(id=k, exact_public_quote=k) for k in w.dynamic()["work"]["work_root"]["scope"]]
    packet = dict(
        task="fixture",
        base_commit="fixture",
        issue="Repair the public example.",
        obligations=rows,
        code=[],
        relations=[],
        confirmed_prerequisites=[],
        team_tokens=pilot.TEAM,
        candidate_member={"eligible": True},
    )
    plan = pilot.opening.fixed(packet)
    plan["members"].append(pilot.opening.C)
    plan["packages"][0]["support"] = [dict(member=pilot.opening.C, role="diagnose")]
    plan.update(
        schedule=[pilot.opening.C],
        newcomer=dict(
            distinct_work="Diagnose the public example",
            recipient=pilot.opening.A,
            reserved_tokens=CALL_BOUND,
            exit_condition="Share the finding",
        ),
    )
    trail = pilot.VersionTrail(root)
    trail.ada_candidates = []
    observer = pilot.native_observer(
        trail, packet, dict(graph=plan, tokens=0, status="SDK control"), "OSA-ID", []
    )(None, "coverage", "O2")
    observer.attach(
        w,
        rt,
        dict(instance_id="fixture", requirements=rows),
        root,
        Signals(),
        dict(instance_id="fixture", base_commit="fixture", problem_statement=packet["issue"]),
    )
    rt.select_next()
    o = rt.step()
    observer.observe(o, {})
    contract = pilot.read(root / "opening-contract.json")
    if (
        o["worker_id"] != pilot.opening.C
        or not o["response"]["ok"]
        or contract["plan"] != pilot.identity(plan)
    ):
        raise ValueError("New opening did not reach the active worker")
    return dict(
        passed=True,
        members=w.live_members(),
        first_member=o["worker_id"],
        first_action=o["decision"]["action"],
        start=pilot.read(root / "trajectory-start.json"),
        activation=contract["receipt"]["after"]["version"],
        audited_graphs=len(list((root / "graph-objects").glob("*.json"))),
        provider_requests=0,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        result = pilot.clone_function(
            fixture.exercise, {**vars(fixture), "install": pilot.stream.managed.workflow.install}
        )(
            Path(tmp),
            graph_control=check,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=pilot.stream.managed.workflow.Execution,
        )
    pilot.save(pilot.DEST / "sdk-entry.json", result)
