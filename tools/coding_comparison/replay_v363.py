"""Historical surface and receipt checks, plus scripted SDK evidence extraction."""

from collections import Counter
from pathlib import Path
import json
import sys
from types import SimpleNamespace

from native_v362 import r
from replay_v362 import archived_runs
from proworksim_coding import pool

ART = r.CODE / "artifacts/local-v363"


def replay():
    def folder(n):
        return r.DATA / f"runs/local-v{n}/generation/D/sympy__sympy-21612"

    cases = archived_runs(folder(361), r.read(folder(361) / "timeline.json"))
    bad = [
        n
        for n, c in cases.items()
        if not c["counted"] and any(x.get("module") == "pytest" for x in c["failures"])
    ]
    assert bad == [594, 629, 668]
    old = folder(362)
    events = r.read(old / "timeline.json")
    files = {r.read(p)["id"]: p for p in (old / "calls/OSA").glob("*/response.json")}
    req = files[events[55]["request"]].with_name("request.json")
    names = [x["function"]["name"] for x in r.read(req)["tools"]]
    assert names == ["KEEP", "END", "REVISE"]
    t = SimpleNamespace(
        package={"A": "P1", "B": "P2"},
        events=events[:55],
        messages={},
        parked={},
        registry={"latest": {}},
        current={"A": "base"},
        task={"pool": "D", "sfd": "pool"},
        plan={"work": {"B": {"inputs": []}}},
    )
    menu = pool.registry(t, 5000000)
    # Historical availability mask; use the new name for the same function.
    subset = {
        ("REVISE_ASSIGNMENT" if n == "REVISE" else n): menu[
            "REVISE_ASSIGNMENT" if n == "REVISE" else n
        ]
        for n in names
    }
    msg = pool.wire(subset, {})
    prompt = msg["messages"][0]["content"]
    assert "WAIT" not in prompt and "ROUTE" not in prompt
    assert all(tool["function"]["name"] + ": " in prompt for tool in msg["tools"])
    intents = []
    for n in (188, 189):
        call = r.read(files[events[n - 1]["request"]])["choices"][0]["message"]["tool_calls"][0]
        args = json.loads(call["function"]["arguments"])
        assert args["product"] == "alternative" and args["focus"]
        # No backfill of observations from later outcomes.
        intents.append(pool.signature(t, dict(objective=args["focus"])))
    assert len(set(intents)) == 2
    r.write(
        ART / "replay.json",
        dict(
            model_calls=0,
            missing_pytest=bad,
            checks=cases,
            original_56=names,
            masked_menu=list(subset),
            prompt=prompt,
            focus_hashes_188_189=intents,
            scope="Historical tool availability and focus only. Different text does not establish distinct scientific evidence.",
        ),
    )


def sdk(paths):
    summary = {}
    for name in paths:
        d = Path(name)
        events = r.read(d / "timeline.json")
        reg = r.read(d / "organization.json")["registry"]
        term = r.read(d / "terminal.json")
        assert term["finished"] and not term["empty_candidate"]
        peers = sorted({e["actor"] for e in events if e["event_type"] == "independent_inspection"})
        arm = {0: "S", 2: "F3", 3: "D"}[len(peers)]
        actions = Counter(e["operation"] for e in events if e["event_type"] == "partner_decision")
        results = [e for e in events if e["event_type"] == "assignment_result"]
        receipts = reg["receipts"]
        for m in peers:
            first = next(
                e for e in events if e["event_type"] == "assignment_presented" and e["actor"] == m
            )
            assert first["access"][0]["independent"] and not first["access"][0]["mail"]
            assert any(
                v["recipient"] == "A" and v["author"] == m and v["seen"] for v in receipts.values()
            )
        if arm == "D":
            checkpoint = r.read(d.with_name(d.name.removesuffix("-continued")) / "consumed.json")
            assert set(checkpoint["states"]) == set(pool.MEMBERS)
            assert set(actions) == {
                "ADD_MEMBER",
                "PAUSE",
                "KEEP",
                "END",
                "ROUTE",
                "REVISE_ASSIGNMENT",
            }
            assert any(e["event_type"] == "pool_resumed" and e["actor"] == "C" for e in events)
            assert (
                events[: len(checkpoint["timeline"]["events"])] == checkpoint["timeline"]["events"]
            )
            assert any(
                v["author"] == "A" and v["recipient"] == "D" and v["seen"]
                for v in receipts.values()
            )
        else:
            assert not actions
        summary[arm] = dict(
            name=d.name,
            delivered=True,
            inspections=peers,
            operations=actions,
            results=Counter(e["status"] for e in results),
            owner_presented=sum(
                bool(v["seen"]) and v["recipient"] == "A" for v in receipts.values()
            ),
            restored_members=4 if arm == "D" else 0,
        )
    assert set(summary) == {"S", "D", "F3"}
    r.write(ART / "sdk.json", dict(model_calls=0, scripted=True, controls=summary))


if __name__ == "__main__":
    replay()
    sdk(sys.argv[1:])
