"""Offline opening-compiler replay and a third-member lifecycle control separate from scored arms."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from jsonschema import ValidationError

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
from prepare_initial_panel_v266 import ART, GEN, read, save, digest
from proworksim import (
    software_evidence_v262 as core,
    software_initial_organization_v266 as initial,
    software_opening_planner as planner,
)
from proworksim.software_fixed_organization_clone_v131 import clone_function


def replay():
    rows = []
    for r in read(ART / "intake.json")["rows"]:
        iid = r["instance_id"]
        p = read(ART / "inputs" / (iid + ".json"))
        folder = GEN / "planning" / iid / "builder/api"
        responses = {}
        for f in folder.glob("*/request.json"):
            request = read(f)
            responses[request["payload"]["request_id"].rsplit(":", 1)[-1]] = read(
                f.with_name("response.json")
            )
        record = dict(task=iid)
        try:
            result = planner.submit(p, responses["draft"])
            record.update(first_compiled=True, first_graph=digest(result))

            def first_only(wire, phase):
                assert phase == "draft"
                return responses[phase]

            assert planner.build(p, first_only)["opening"] == result
        except (ValueError, ValidationError) as exc:
            record.update(first_compiled=False, reason=str(exc).splitlines()[0])
        rows.append(record)
    return rows


def lifecycle(w, rt, root):
    a, b, c = fixture.POOL
    g = initial.graph
    packet = dict(
        obligations=[
            dict(id="behavior", exact_public_quote="make value 2"),
            dict(id="regression", exact_public_quote="preserve behavior"),
        ],
        code=[],
        relations=[],
        confirmed_prerequisites=[],
    )
    plan = initial.baseline(packet)
    w.freeze_worker_graph()
    initial.activate(w, rt, packet, plan, digest(packet))
    moves = []

    def change(ops, producer, receiver):
        s = g.ctrl.public_state(w, rt, {"control": {"ordinal": len(moves)}}, "O-DYNAMIC")
        key = g.sha(ops)[:16]
        s["candidates"][key] = g.candidate(ops, producer, receiver, "bounded independent diagnosis")
        rec = g.activate(w, rt, s, fixture.answer(s, key))
        assert rec["status"] == "CHANGE"
        moves.append(
            dict(
                operations=ops,
                version=rec["version_after"],
                members=w.live_members(),
                paused=list(w.control()["paused"]),
            )
        )
        return rec

    change(
        [
            g.op("JOIN", member=c),
            g.op("ROLE", member=c, task="work_root", role="diagnose"),
            g.op("LINK", member=c, peer=a, task="work_root"),
            g.op("TURN", member=c),
        ],
        c,
        a,
    )
    assert rt.opportunities == 0 and c in rt.policies
    for _ in range(5):
        rt.select_next()
        v = rt.step()
        if v["worker_id"] == c:
            break
    assert v["worker_id"] == c and v["response"]["ok"]
    change([g.op("PAUSE", member=c)], a, b)
    assert c in w.control()["paused"]
    change([g.op("RESUME", member=c)], c, a)
    change([g.op("RETIRE", member=c, successor=a)], a, b)
    assert rt.stopped[c] == "retired" and w._task("work_root")["owner"] == a
    return dict(
        moves=moves, third_member_actual_tool=v["decision"]["action"], third_member_paid_calls=0
    )


if __name__ == "__main__":
    records = replay()
    with TemporaryDirectory(dir=GEN / "scratch") as tmp:
        outcome = clone_function(fixture.exercise, {**vars(fixture), "install": core.install})(
            Path(tmp),
            graph_control=lifecycle,
            scripted_action=lambda m, w: ("list_files", {}),
            execution_factory=core.Execution,
        )
    save(
        ART / "supplemental-controls.json",
        dict(
            provider_calls=0,
            original_drafts=records,
            first_compiled=sum(r["first_compiled"] for r in records),
            opening_lifecycle=outcome,
            scope="Offline replay and scripted SDK control only. No replacement score, graph or worker in the frozen 32 branches.",
        ),
    )
