"""Disposable OpenHands SDK controls. No inference or paid service."""

import json
from tempfile import TemporaryDirectory
from pathlib import Path

from check_v352r import Script, answer, execute, opening, ROOT, public_task, FACTORS, check_surface
from verify_wait_v352r import Routing
from proworksim_coding.decision_contract import digest


def split(graph, name):
    core = ("member", "role", "angle")
    if name == "SELECT_TEAM":
        return answer(
            name,
            dict(
                team=[
                    {k: p[k] for k in core}
                    for p in sorted(graph["team"], key=lambda r: r["member"] != graph["integrator"])
                ],
            ),
        )
    assert name == "CONNECT_TEAM"
    return answer(
        name,
        {
            p["member"]: {
                k: v
                for k, v in p.items()
                if k not in core and not (k == "deliver_to" and v == p["member"])
            }
            for p in graph["team"]
        },
    )


class Trial(Script):
    def __init__(self, arm, used=0):
        super().__init__(used)
        self.arm = arm
        self.snaps = {}
        self.fed = []
        self.join = False

    def __call__(self, m, wire):
        if m == "OSA":
            self.used += 100
            self.calls[m] += 1
            if self.arm == "opening":
                graph = dict(
                    team=[
                        dict(member="A", role="implement", angle="behavior", contacts=["B"]),
                        dict(member="B", role="analyst", angle="alternative", contacts=["A"]),
                    ],
                    integrator="A",
                )
                result = split(graph, wire["tools"][0]["function"]["name"])
            elif self.calls[m] == 1:
                structural, schedule = FACTORS[self.arm]
                edit = answer("CHANGE_STRUCTURE", dict(team=[dict(member="B", check="entry")]))
                timing = answer("SET_SCHEDULE", dict(next_member="A"))
                if self.join:
                    edit = answer(
                        "CHANGE_STRUCTURE",
                        dict(team=[dict(member="C", role="verify", angle="entry", check="entry")]),
                    )
                    timing = answer("SET_SCHEDULE", dict(next_member="C"))
                result = edit if structural else timing
                if structural and schedule:
                    result["choices"][0]["message"]["tool_calls"] += timing["choices"][0][
                        "message"
                    ]["tool_calls"]
            else:
                result = answer("KEEP", {})
        else:
            state = check_surface(wire)
            if state["coordination"].get("peer_activity"):
                self.fed.extend((m, r["event"]) for r in state["coordination"]["peer_activity"])
            result = super().__call__(m, wire)
        self.snaps[result["id"]] = digest(wire["messages"]), digest(wire["tools"])
        return result


class Wait(Routing):
    def __call__(self, m, wire):
        if m != "OSA":
            return super().__call__(m, wire)
        self.used += 100
        self.calls[m] += 1
        return split(self.plan, wire["tools"][0]["function"]["name"])


def main():
    task = public_task(ROOT / "artifacts/local-v344/panel.json", "sphinx-doc__sphinx-8548")
    task.update(reliable=True, contract_v354=True)
    results = {}
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        build = Trial("opening")
        point = opening(task, build, tmp / "opening")
        assert build.calls["OSA"] == 2 and not any(
            e["event_type"] == "opening_fallback" for e in point["timeline"]["events"]
        )
        for arm, flags in FACTORS.items():
            model = Trial(arm, build.used)
            term, t = execute(task, arm, model, tmp / arm, boundary=point)
            assert term["delivery_status"] == "DELIVERED" and model.received, (arm, term, model.fed)
            if arm == "G00":
                initial = model.first
            assert model.first == initial
            edits = [e for e in t.events if e["event_type"] == "proposal"]
            assert bool(edits) == (arm != "G00")
            dims = edits[0]["structural"] if edits else []
            assert ("D5" in dims, "D7" in dims) == flags
            actual = {}
            for e in t.events:
                if e["event_type"] == "assessment":
                    assert e["status"] != "invalid", e
                    actual[e["request"]] = e["snapshot"]
                for r in e.get("snapshots", []):
                    actual[r["request"]] = r
            assert {
                k: (r["prompt_hash"], r["schema_hash"]) for k, r in actual.items()
            } == build.snaps | model.snaps
            assert len(set(model.fed)) == len(model.fed) > 0
            results[arm] = dict(
                changes=dims,
                requests=len(model.snaps),
                feed=len(model.fed),
                status=term["delivery_status"],
            )
        trial = Trial("G11", build.used)
        trial.join = True
        term, t = execute(task, "G11", trial, tmp / "join", boundary=point)
        change = next(e for e in t.events if e["event_type"] == "graph_commit")
        first = next(e for e in t.events[change["event_id"] :] if e["event_type"] == "action")
        assert change["order"] == ["C"] and first["actor"] == "C" and term["finished"]
        results["join_and_prioritize"] = dict(
            first=first["actor"], operations=change["operations"], status=term["delivery_status"]
        )
        iid = "sphinx-doc__sphinx-7889"
        task = public_task(ROOT / "artifacts/local-v351/panel.json", iid)
        task.update(reliable=True, contract_v354=True)
        graph = json.loads(
            (ROOT / "runs/local-v351/generation/D2" / iid / "timeline.json").read_bytes()
        )[389]["graph"]
        w = Wait(graph, 0)
        point = opening(task, w, tmp / "wait")
        assert len(point["states"]) == 4
        term, t = execute(task, "G00", w, tmp / "release", boundary=point)
        assert w.mail and w.released and w.ending and term["finished"]
        results["Sphinx7889"] = dict(
            derived_from_event=390,
            received_other=w.mail,
            report_released=w.released,
            only_owner=w.ending,
            export=term["delivery_status"],
        )
    print(
        json.dumps(
            dict(
                scripted=True, model_calls=0, opening=2, same_initial_context=True, results=results
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
