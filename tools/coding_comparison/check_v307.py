"""SDK probe for all four variants plus visibility and version controls on replay."""

import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_v307 import ARMS, DEST, PANEL, TASKS, old, pilot, graph
from check_opening_experience_v296 import fixture
from proworksim import software_fixed_pair_v307 as mod


def check_wire(actor, wire, arm):
    assert mod.COMMON in wire["messages"][0]["content"]
    assert ("Active duties for " + actor in wire["messages"][0]["content"]) == (arm in "BD")
    assert wire["messages"][-1]["content"].startswith(mod.CONTEXT) == (arm in "CD")
    if arm in "BD":
        assert (mod.PROBE if actor == "member_002" else mod.BUILD) in wire["messages"][0]["content"]


def control(arm):
    stack = mod.workflow(arm)
    seen = []

    def action(who, wire):
        check_wire(who, wire, arm)
        seen.append(
            dict(
                actor=who,
                request=old.identity(wire),
                tools=[v["function"]["name"] for v in wire["tools"]],
            )
        )
        return ("submit_integration", {}) if who == "member_001" else ("list_files", {})

    def exercise(w, rt, tmp):
        w.freeze_worker_graph()
        packet = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": False},
            team_tokens=5000000,
        )
        after = pilot.opening.activate(w, rt, packet, graph(packet))["after"]
        for _ in range(5):
            rt.select_next()
            result = rt.step()
            assert result["response"]["ok"]
            if w.protocol().get("terminal"):
                break
        assert w.protocol()["terminal"] == "DELIVERED"
        assert {x["actor"] for x in seen} == {"member_001", "member_002"}
        return after, seen

    with TemporaryDirectory() as tmp:
        return old.bind(fixture.exercise, install=stack.install)(
            Path(tmp),
            organization_id="FREE2",
            execution_factory=stack.Execution,
            graph_control=exercise,
            scripted_action=action,
        )


def replay(g):
    from run_adaptation_pilot_v279 import worker_view

    counts = 0
    for task in TASKS:
        pk = old.read(DEST / "inputs" / (task + ".json"))
        plan = old.read(DEST / "graphs" / (task + ".json"))
        assert graph(pk) == plan
        for actor in plan["members"]:
            raw = worker_view(pk, plan, actor, g["version"])
            peer = next(m for m in plan["members"] if m != actor)
            msg = dict(
                recipient=actor,
                actor_id=peer,
                sequence=9,
                body="unconfirmed alternative",
                task_id="public_check",
            )
            wire = dict(
                messages=[
                    dict(role="system", content="sdk"),
                    dict(role="user", content=json.dumps(raw)),
                    dict(role="user", content=json.dumps(dict(observation=dict(messages=[msg])))),
                    dict(
                        role="tool",
                        content=json.dumps(
                            dict(
                                ok=True,
                                result=dict(
                                    executed=True,
                                    report_id="previous",
                                    passed=True,
                                    source_reference=dict(object_id="o", version_id="v1"),
                                ),
                            )
                        ),
                    ),
                ]
            )
            variants = {}
            for a in ARMS:
                request = deepcopy(wire)
                mod.render(
                    request, g, actor, "worker", a, 5000000, dict(object_id="o", version_id="v2")
                )
                check_wire(actor, request, a)
                messages = request["messages"]
                assert msg in json.loads(messages[2]["content"])["observation"]["messages"]
                if a in "CD":
                    card = json.loads(messages[-1]["content"].split("\n", 1)[1])
                    assert card["collaboration"]["visible_peer_messages"][0]["sequence"] == 9
                    assert not card["local"]["recent_visible_evidence"][0]["on_own_current_version"]
                variants[a] = messages
            a, b, c, d = (variants[k] for k in ARMS)
            assert (
                a[0] == c[0]
                and b[0] == d[0]
                and a[1:] == b[1:]
                and c[1:] == d[1:]
                and c[1:-1] == a[1:]
            )
            counts += 1
    return counts


if __name__ == "__main__":
    data = {a: control(a) for a in ARMS}
    g = data["A"][0]
    for after, seen in data.values():
        assert after == g
        assert [(v["actor"], v["tools"]) for v in seen] == [
            (v["actor"], v["tools"]) for v in data["A"][1]
        ]
    old.save(
        DEST / "sdk.json",
        dict(
            model_calls=0,
            panel=old.digest(PANEL),
            module=old.digest(Path(mod.__file__)),
            same_graph_and_tools=True,
            paired_replays=replay(g),
            sdk={
                a: [dict(actor=v["actor"], wire=v["request"], tools=len(v["tools"])) for v in items]
                for a, (_, items) in data.items()
            },
        ),
    )
