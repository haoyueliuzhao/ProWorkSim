"""Guidance delivery correction. Token estimation is side-effect free; acknowledge on return."""

import sys
import json
import sqlite3
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_v309_r1 as adapter
from run_v309_r1 import base, old, batch, TASKS, CASH, RESERVE, CAP

V = base.V + "-r2"
DEST = base.DEST.with_name(V)
GEN = base.GEN.with_name(V)
PLAN = DEST / "protocol.json"
ARMS = ["B", "D"]
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)


class Factors(adapter.Factors):
    def project(self, actor, card, summary):
        card["public_behavior_summary"] = summary
        if self.guide and actor in self.notes:
            card["optional_technical_guidance"] = self.notes[actor]
        return card

    def acknowledge(self, route, payload, body):
        actor = payload["member_id"]
        wire = payload["wire"]
        if (
            route != "/chat/completions"
            or not body.get("choices")
            or not wire.get("tools")
            or actor not in self.notes
        ):
            return
        text = wire["messages"][-1]["content"]
        if not text.startswith(base.mod.prior.pair.CONTEXT + "\n"):
            return
        actual = json.loads(text.split("\n", 1)[1]).get("optional_technical_guidance")
        if actual == self.notes[actor]:
            del self.notes[actor]


def workflow(factors, spec):
    stack = base.mod.workflow(factors, spec)

    class Execution(stack.Execution):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            post = self.worker.backend

            def dispatch(route, payload):
                result = post(route, payload)
                factors.acknowledge(route, payload, result)
                return result

            self.worker.backend = dispatch

    return SimpleNamespace(**{**vars(stack), "Execution": Execution})


def verify():
    import check_v307 as sdk

    sentinel = {"decision": "no-api-check", "suggestion": "transport marker"}
    checks = {}
    for a in ARMS:
        f = Factors(a)
        f.notes["member_002"] = sentinel
        m = "member_002"
        assert f.project(m, {}, {}) == f.project(m, {}, {})
        seen = []

        def check(actor, wire, arm):
            value = json.loads(wire["messages"][-1]["content"].split("\n", 1)[1]).get(
                "optional_technical_guidance"
            )
            if actor == m:
                assert value == sentinel
            else:
                assert value is None
            seen.append(actor)

        control = old.bind(
            sdk.control,
            mod=SimpleNamespace(workflow=lambda arm: workflow(f, base.scope(TASKS[0]))),
            graph=base.graph,
            check_wire=check,
        )
        g, items = control(a)
        assert m in seen and not f.notes and g["version"] == 4
        checks[a] = dict(
            delivered_to=m,
            cleared_after_real_response=True,
            tools=[old.identity(i["tools"]) for i in items],
        )
    return dict(provider_calls=0, sdk=checks)


def protocol():
    p = adapter.protocol()
    if p != old.read(adapter.PLAN):
        raise ValueError("Parent drift")
    return {
        **p,
        "arms": ARMS,
        "revision": V,
        "workers": 8,
        "graders": 1,
        "parent_adapter": old.digest(adapter.PLAN),
        "delivery_source": old.digest(Path(__file__)),
        "transport": old.read(DEST / "delivery-check.json"),
        "intake": "Keep original A and r1 C. B,D guidance attaches through preview and is consumed only at a real response. All prior B,D are separate technical records, never scored as valid arms.",
    }


def main():
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        check = verify()
        assert (
            check["sdk"]["B"]["tools"]
            == check["sdk"]["D"]["tools"]
            == old.read(base.DEST / "sdk.json")["tools"]["B"]
        )
        old.freeze_file(DEST / "delivery-check.json", check)
        with sqlite3.connect(CASH) as db:
            prior = [
                dict(task=t, arm=a, calls=n, settled_tokens=k, nanoyuan=y)
                for t, a, n, k, y in db.execute(
                    "select task,arm,count(*),sum(tokens),sum(amount) from calls where arm in (?,?) and status='settled' group by task,arm order by task,arm",
                    tuple(adapter.V + "-" + a for a in ARMS),
                )
            ]
        old.freeze_file(DEST / "interrupted.json", prior)
        return old.freeze_file(PLAN, protocol())
    p = protocol()
    if old.read(PLAN) != p:
        raise ValueError("Protocol changed")
    if cmd == "go":
        (GEN / "logs").mkdir(parents=True, exist_ok=True)
        admit = old.bind(
            batch.admit, GEN=GEN, CASH=CASH, TASKS=TASKS, ARMS=ARMS, RESERVE=RESERVE, CAP=CAP
        )
        return old.bind(
            batch.go,
            GEN=GEN,
            DEST=DEST,
            CASH=GEN / "queue.lock",
            TASKS=TASKS,
            ARMS=ARMS,
            admit=admit,
            execute=execute,
            grade=grade,
        )(p)
    iid, a = args
    if a.removesuffix("-delivery") not in ARMS or iid not in TASKS:
        raise ValueError("Invalid task or arm")
    mod = SimpleNamespace(**{**vars(base.mod), "Factors": Factors, "workflow": workflow})
    return old.bind(
        base.main,
        GEN=GEN,
        DEST=DEST,
        V=V,
        ARMS=ARMS,
        PLAN=PLAN,
        invoke=invoke,
        mod=mod,
        protocol=protocol,
    )()


if __name__ == "__main__":
    main()
