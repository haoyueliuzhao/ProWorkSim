"""Unpaid real SDK controls: three-member opening, dependency, funding, transfer, integration and exit."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, GEN, save
import check_membership_v247 as membership
import run_managed_coding as managed
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim import software_adaptive_opening as opening
from proworksim.software_graph_execution_v230 import CALL_BOUND


def graph_control(w, rt, directory):
    packet = dict(
        obligations=[{"id": s} for s in w.dynamic()["work"]["work_root"]["scope"]],
        code=[],
        relations=[],
        confirmed_prerequisites=[],
        team_tokens=5000000,
        candidate_member=dict(eligible=True),
    )
    upstream, downstream = [r["id"] for r in packet["obligations"]]
    packet["confirmed_prerequisites"] = [
        dict(id="E1", upstream_obligation=upstream, downstream_obligation=downstream)
    ]
    p = opening.fixed(packet)
    p["members"].append(opening.C)
    import copy

    a, b = copy.deepcopy(p["packages"][0]), copy.deepcopy(p["packages"][0])
    a.update(id="upstream", scope=[upstream], evidence=[upstream], owner=opening.A)
    b.update(id="downstream", scope=[downstream], evidence=[downstream], owner=opening.B)
    a["support"] = [dict(member=opening.C, role="diagnose")]
    p.update(
        packages=[a, b],
        schedule=[opening.C],
        newcomer=dict(
            distinct_work="Independent public diagnosis of upstream behavior",
            recipient=opening.A,
            exit_condition="after accepted diagnosis",
            reserved_tokens=CALL_BOUND,
        ),
        relations=[
            dict(upstream="upstream", downstream="downstream", kind="must_wait", evidence="E1")
        ],
    )
    broken = copy.deepcopy(p)
    broken["schedule"] = []
    try:
        opening.compile_plan(packet, broken)
    except ValueError:
        pass
    else:
        raise ValueError("Unfunded join accepted")
    w.freeze_worker_graph() if hasattr(w, "freeze_worker_graph") else None
    r = opening.activate(w, rt, packet, p)
    after = r["after"]
    assert (
        opening.C in rt.policies
        and after["work"]["downstream"]["owner"] == opening.B
        and after["work"]["downstream"]["dependencies"] == ["upstream"]
        and after["priority"][0] == opening.C
    )
    assert [x["graph"]["version"] for x in r["history"]] == list(range(1, after["version"] + 1))
    return dict(
        versions=[x["graph"]["version"] for x in r["history"]],
        operations=r["operations"],
        joined_session=opening.C in rt.policies,
        reserved_next=after["priority"][0],
        unfunded_join_refused=True,
        dependency=after["work"]["downstream"]["dependencies"],
        source=r["source"],
    )


def run():
    root = GEN / "sdk-control"
    root.mkdir(exist_ok=True, parents=True)
    for label, cb in [("membership", None), ("opening-r2", graph_control)]:
        f = ART / "engineering" / ("sdk-" + label + ".json")
        if f.exists():
            continue
        with TemporaryDirectory(dir=root, prefix=label + "-") as tmp:
            try:
                exercise = (
                    clone_function(
                        membership.exercise,
                        {**vars(membership), "install": managed.workflow.install},
                    )
                    if cb
                    else membership.exercise
                )
                r = exercise(
                    Path(tmp),
                    graph_control=cb,
                    execution_factory=managed.workflow.Execution if cb else None,
                )
                save(f, dict(passed=True, result=r, model_calls=0))
            except Exception as e:
                save(f, dict(passed=False, error=repr(e), model_calls=0))
                raise


if __name__ == "__main__":
    run()
