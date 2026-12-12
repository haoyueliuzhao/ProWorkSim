"""Exercise the outgoing SDK payload, including refreshed assignments, without a provider."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_autonomous_v305 as prior
from check_opening_experience_v296 import fixture, sdk_control
from proworksim import software_role_context_v306 as view
from proworksim.software_benchmark_deepseek_contract_v105 import OUTPUT_NANOYUAN

old = prior.old
DEST = prior.DEST.with_name("osa-role-v306")
TASKS = (prior.TASKS[0], prior.TASKS[3])


def sdk(arm):
    workflow = view.workflow(prior.team_workflow, arm)
    calls = []

    def action(who, wire):
        text = wire["messages"][0]["content"]
        assert (who in text and "Active duties for" in text) == (arm != "S")
        if arm == "S":
            assert "partner review" not in text and "send_message" not in {
                v["function"]["name"] for v in wire["tools"]
            }
        calls.append(dict(actor=who, wire=old.identity(wire)))
        return ("submit_integration", {}) if who == "member_001" else ("list_files", {})

    def check(world, runtime, tmp):
        if arm == "S":
            world.freeze_worker_graph()
        else:
            sdk_control(world, runtime, tmp)
        for _ in range(5):
            runtime.select_next()
            e = runtime.step()
            assert e.get("response", {}).get("ok"), str(e)[:300]
            if world.protocol().get("terminal"):
                break
        assert world.protocol()["terminal"] == "DELIVERED"
        assert len(set(v["actor"] for v in calls)) == (1 if arm == "S" else 2)
        return calls

    with TemporaryDirectory() as tmp:
        return old.bind(fixture.exercise, install=workflow.install)(
            Path(tmp),
            organization_id="S1" if arm == "S" else "FREE2",
            execution_factory=workflow.Execution,
            graph_control=check,
            scripted_action=action,
        )


def run():
    assert OUTPUT_NANOYUAN == 8000
    checks = []
    for iid in TASKS:
        pk = old.read(prior.DEST / "inputs" / (iid + ".json"))
        folder = prior.GEN / "F0" / iid
        plan = old.read(folder / "opening.json")["graph"]
        prior.pilot.opening.compile_plan(pk, plan)
        g = old.read(folder / "episode/opening-contract.json")["receipt"]["after"]
        seen = set()
        for f in sorted(
            (folder / "episode/api").glob("*/request.json"), key=lambda x: x.stat().st_mtime
        ):
            p = old.read(f)["payload"]
            actor = p["member_id"]
            if actor in seen or not p["wire"].get("tools"):
                continue
            seen.add(actor)
            wires = {}
            for a in "ABCD":
                wire = view.deepcopy(p["wire"])
                view.render(
                    wire,
                    g,
                    actor,
                    "worker",
                    prompt=a in "BD",
                    context=a in "CD",
                    solo=False,
                    early=True,
                    remaining=750000,
                    version="v1",
                )
                wires[a] = wire
                assert wire["tools"] == p["wire"]["tools"]
                assert any(
                    view.deduplicate(pk["issue"]) in json.loads(x["content"]).get("role_task", "")
                    for x in wire["messages"]
                    if x["role"] == "user" and x["content"].startswith("{")
                )
            assert wires["A"]["messages"][1:] == wires["B"]["messages"][1:]
            assert wires["C"]["messages"][1:] == wires["D"]["messages"][1:]
            assert wires["A"]["messages"][0] == wires["C"]["messages"][0]
            assert wires["B"]["messages"][0] == wires["D"]["messages"][0]
            checks.append(
                dict(
                    iid=iid,
                    worker=actor,
                    prefix=p["prompt_upper_bound"],
                    source_issue=len(pk["issue"]),
                    display_issue=len(view.deduplicate(pk["issue"])),
                    variants={a: old.identity(w) for a, w in wires.items()},
                )
            )
            if len(seen) == 2:
                break
    assert len(checks) == 4
    out = dict(replays=checks, sdk={a: sdk(a) for a in ["D", "S"]}, model_calls=0)
    old.save(DEST / "admission.json", out)


if __name__ == "__main__":
    run()
