"""Capture the actual SDK wire after a roster allocation; check refresh on a changed graph."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_complementarity_v306 as run
import check_role_v306 as gate

old = run.old
dest = run.CHECKS
plan = old.read(dest.with_name(run.FULL) / "protocol.json")
assert plan["prompts"] == dict(
    opening=run.OPEN, repair=run.REPAIR, midtask=run.MID, worker=run.prior.WORKER
)
for row in plan["rows"]:
    pk = old.bind(old.packet, DEST=dest.with_name(run.FULL))(row)
    run.pilot.opening.compile_plan(pk, run.pilot.opening.fixed(pk))


def sdk(arm):
    calls = []
    flow = run.worker_stack(arm)

    def action(who, wire):
        system = wire["messages"][0]["content"]
        assert (run.prior.WORKER in system) == (arm != "S")
        if arm != "S":
            assert "Active duties for " + who in system
            card = json.loads(wire["messages"][-1]["content"].split("\n")[-1])
            assert card["local"]["member"] == who
            if arm == "F0+" and who == "member_002":
                assert "owner" in card["local"]["work"]["public_check"]["duties"]
        calls.append(
            dict(actor=who, actual_wire=old.identity(wire), common=run.prior.WORKER in system)
        )
        if who == "member_001" and (arm == "S" or len(set(c["actor"] for c in calls)) == 2):
            return "submit_integration", {}
        return "list_files", {}

    def exercise(world, runtime, tmp):
        if arm == "F0+":
            gate.sdk_control(world, runtime, tmp)
        else:
            world.freeze_worker_graph()
        for _ in range(6):
            runtime.select_next()
            result = runtime.step()
            assert result["response"]["ok"]
            if world.protocol().get("terminal"):
                break
        assert world.protocol()["terminal"] == "DELIVERED"
        return calls

    with gate.TemporaryDirectory() as tmp:
        return old.bind(gate.fixture.exercise, install=flow.install)(
            Path(tmp),
            organization_id="S1" if arm == "S" else "FREE2",
            execution_factory=flow.Execution,
            graph_control=exercise,
            scripted_action=action,
        )


def refresh():
    ep = run.prior.GEN / "F0" / gate.TASKS[0] / "episode"
    g = old.read(ep / "opening-contract.json")["receipt"]["after"]
    p = next(
        x
        for x in (old.read(f)["payload"] for f in (ep / "api").glob("*/request.json"))
        if x["member_id"] == "member_002" and x["wire"].get("tools")
    )
    snapshots = []
    for changed in [False, True]:
        if changed:
            g["version"] += 1
            g["roles"] = {}
            g["work"]["pkg_unit_repro"].update(owner="member_001", reviewer="member_002")
            g["work"]["pkg_fix"].update(owner="member_002", reviewer=None)
            g["priority"] = ["member_002"]
        wire = deepcopy(p["wire"])
        run.role.render(
            wire,
            g,
            "member_002",
            "worker",
            prompt=True,
            context=True,
            solo=False,
            early=False,
            remaining=600000,
            version="v2",
        )
        card = json.loads(wire["messages"][-1]["content"].split("\n")[-1])
        jobs = card["local"]["work"]
        assert card["organization"]["version"] == g["version"]
        assert ("owner" in jobs["pkg_fix"]["duties"]) == changed
        assert ("review" in jobs["pkg_unit_repro"]["duties"]) == changed
        snapshots.append(dict(version=g["version"], jobs=jobs, wire=old.identity(wire)))
    return snapshots


result = dict(
    model_calls=0,
    sdk={a: sdk(a) for a in plan["arms"]},
    synthetic_reassignment=refresh(),
    runner=old.digest(Path(run.__file__)),
)
old.save(dest / "full-sdk.json", result)
