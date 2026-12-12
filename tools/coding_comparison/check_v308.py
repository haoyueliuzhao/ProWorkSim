"""Native SDK treatment checks plus controller-wire replay and public evidence controls."""

from pathlib import Path
from copy import deepcopy
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_v308 import ARMS, DEST, PANEL, GEN, old, pilot
import check_v307 as last
import opening_v308 as plan
from proworksim import software_coordination_v308 as mod


def test_wire(actor, wire, arm):
    system = wire["messages"][0]["content"]
    assert mod.pair.COMMON in system
    assert (mod.pair.CONTEXT in wire["messages"][-1]["content"]) == (arm != "A")
    assert ("Active duties for " + actor in system) == (arm != "A")
    if arm != "A":
        assert (mod.DIAGNOSE if actor == "member_002" else mod.pair.BUILD) in system


def run():
    def graph(pk):
        return plan.compile_graph(pk, plan.FALLBACK)

    sdk = old.bind(last.control, check_wire=test_wire, mod=mod, graph=graph)
    controls = {arm: sdk(arm) for arm in ARMS}
    after = controls["A"][0]
    assert all(x[0] == after for x in controls.values())
    assert [x["tools"] for x in controls["A"][1]] == [x["tools"] for x in controls["C"][1]]
    for choice in plan.SPEC["properties"]["mode"]["enum"]:
        for r in old.read(PANEL)["rows"]:
            pk = old.bind(old.packet, DEST=DEST)(r)
            plan.compile_graph(pk, dict(plan.FALLBACK, mode=choice))
    sample = deepcopy(after)
    sample["work"]["public_check"]["expected_product"] = "verification: named input"
    text = mod.role_text(sample, "member_002", mod.pair.v306.assignments(sample, "member_002"))
    assert mod.VERIFY in text and mod.DIAGNOSE not in text
    src = dict(object_id="w2", version_id="v2")

    def observe(op, r, ok=True):
        return mod.evidence(
            dict(
                worker_id="member_002",
                decision=dict(action=op, arguments={"selection": {"targets": ["public"]}}),
                response=dict(ok=ok, result=r),
            ),
            7,
            {
                "4": dict(
                    sender="member_002",
                    recipient="member_001",
                    sender_version=src,
                    claim="a reported finding",
                )
            },
        )

    report = observe(
        "run_tests", dict(source_reference=src, executed=True, passed=False, counts=dict(failed=1))
    )
    journal = mod.Journal()
    assert journal.push(report)["reason"] == "first peer evidence"
    assert journal.push(dict(report, id="E8", step=8)) is None
    assert journal.push(dict(report, step=9, id="E9", source=dict(src, version_id="v3")))
    assert not observe("run_tests", dict(source_reference=src, executed=True), False)
    assert not observe("handoff_patch", dict(channel_request={"status": "pending"}))
    assert not observe("send_message", dict(message_sequence=2))
    claim = observe("send_message", dict(message_sequence=4))
    assert claim["observed"] is None and claim["adoption"] == "unknown"
    assert journal.push(dict(claim, step=10, id="E10"))
    merged = observe(
        "integrate_patch", dict(source_reference=src, paths=["test.py"], patch_id="patch-1")
    )
    assert merged["adoption"] == "merged only" and journal.push(dict(merged, id="E11", step=11))
    state = old.read(
        next((GEN.with_name("osa-role-full-v306") / "F0+").glob("*/episode/decisions/*/state.json"))
    )
    state["project_graph"]["trigger"]["coordination"] = journal.packet()
    controller = pilot.former.stream.managed.policy
    wire = mod.amend(controller.wire(state), state)
    packet = json.loads(wire["messages"][-1]["content"])
    assert packet["project"]["trigger"]["coordination"] == journal.packet()
    assert mod.COORDINATE in wire["messages"][0]["content"]
    controller.checked(state, pilot.frozen_keep(state))
    old.save(
        DEST / "sdk.json",
        dict(
            panel=old.digest(PANEL),
            module=old.digest(Path(mod.__file__)),
            opening=old.digest(Path(plan.__file__)),
            model_calls=0,
            identical_graph=True,
            compiler_plans=9,
            public_record_replay=old.identity(wire),
            sdk={
                a: [
                    dict(actor=x["actor"], wire=x["request"], tools=old.identity(x["tools"]))
                    for x in c[1]
                ]
                for a, c in controls.items()
            },
        ),
    )


if __name__ == "__main__":
    run()
