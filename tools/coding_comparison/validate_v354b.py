"""Isolated follow-up on opening representation only. No worker runs or scoring."""

# ruff: noqa: E402
from pathlib import Path
import sys
import os
import json

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
# When the previous cohort is still active, run the exact new package from an isolated copy.
PKG = ROOT / "runs/v354b-build/proworksim_coding"
if not PKG.is_dir():
    PKG = ROOT / "src/proworksim_coding"
sys.path[:0] = [str(PKG.parent), str(HERE.parent)]
from proworksim_coding import decision_contract as dc
import validate_v354 as queue
from validate_v354 import pilot, base, write, read, Local, GraphWindow, Timeline, initialize, digest

ART = ROOT / "artifacts/local-v354b"
PLAN = ART / "protocol.json"


def admission(units):
    blocked = set()
    for row in (ROOT / "runs/local-v354a/progress.jsonl").read_text().splitlines():
        e = json.loads(row)
        if e["event"] == "loading":
            blocked.add(e["card"])
        if e["event"] == "released":
            blocked.discard(e["card"])
    return [c for c in base.admission(units) if c not in blocked][
        : max(0, 4 - len(blocked) - len(units))
    ]


def freeze():
    previous = read(ROOT / "artifacts/local-v354a/protocol.json")
    jobs = [[iid, "opening"] for iid, _ in previous["jobs"]]
    jobs.append(["joint-control", "syntax"])
    assert len(jobs) == 13 and dc.VERSION == "v354.2" and not PLAN.exists()
    if not all(
        (ROOT / "runs/local-v354a/generation" / key / iid / "opening.json").exists()
        for iid, key in previous["jobs"]
    ):
        raise ValueError("wait for all initial observations")
    files = {
        s: h for s, h in previous["files"].items() if not s.startswith("src/proworksim_coding/")
    }
    files[str(HERE.relative_to(ROOT))] = digest(HERE)
    files["tools/coding_comparison/validate_v354.py"] = digest(HERE.with_name("validate_v354.py"))
    sources = {p.name: digest(p) for p in PKG.glob("*.py")}
    assert all(
        previous["files"]["src/proworksim_coding/" + k] == v
        for k, v in sources.items()
        if k != "decision_contract.py"
    )
    ART.mkdir(exist_ok=True)
    write(
        PLAN,
        dict(
            version=dc.VERSION,
            jobs=jobs,
            seed=previous["seed"],
            model=previous["model"],
            revision=previous["revision"],
            team_tokens=previous["team_tokens"],
            thinking=True,
            context=131072,
            osa_output=6144,
            files=files,
            sources=sources,
            design="12 opening-only comparisons with v354a, same tasks and seed. First roster entry is the owner. Strict staged tools and explicit cycle feedback. Additional instructed two-call positive control excluded from autonomous results.",
        ),
    )


def trial(iid, key, slot, plan):
    if key == "opening":
        return queue.run(iid, key, slot, plan)
    d = pilot.WORK / "generation" / key / iid
    d.mkdir(parents=True, exist_ok=False)
    m = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        d,
        plan["team_tokens"],
        plan["model"],
        plan["seed"],
    )
    m.audit_contract = True
    t = Timeline(
        dict(
            base_tree="base",
            requirements={"R1": "Verify the public entry point."},
            flow=True,
            verification=True,
            adaptive=True,
            reliable=True,
            contract_v354=True,
            factor="G11",
        )
    )
    initialize(t, None, "K")
    goal = "Controlled organization interface exercise. Change only member B check to entry and give B the next action. Return both operations together now."
    response = dc.decide(t, m, dict(organization=t.plan, controlled_request=goal, recent=[]))
    if response:
        GraphWindow("O", d).apply(t, response)
    test = bool(
        response
        and set(response["operations"]) == {"CHANGE_STRUCTURE", "SET_SCHEDULE"}
        and set(response["dims"]) == {"D5", "D7"}
        and t.queue == ["B"]
        and next(p for p in t.plan["team"] if p["member"] == "B")["check"] == "entry"
    )
    write(d / "result.json", dict(control=goal, joint=test, tokens=m.used, events=t.events))


def main(op, *args):
    if not os.getuid():
        raise PermissionError()
    os.umask(0o077)
    queue.HERE = HERE
    queue.PROFILE = "v354b"
    queue.IPC = ROOT / "runs/b4"
    queue.PLAN = PLAN
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    if any(digest(PKG / k) != v for k, v in plan["sources"].items()):
        raise ValueError("source drift")
    if op in ("queue", "generate"):
        base.configure(queue.PROFILE, HERE)
        if any(digest(ROOT / k) != v for k, v in plan["files"].items()):
            raise ValueError("source drift")
        if op == "queue":
            with (pilot.WORK / "started").open("x"):
                return pilot.queue(
                    plan,
                    admission=admission,
                    decision_summary=queue.finish,
                    lifetime=queue.LIFE - 300,
                )
        if list(args[:2]) not in plan["jobs"]:
            raise ValueError(args)
        return trial(*args, plan)
    if op not in ("launch", "serve"):
        raise ValueError(op)
    queue.main(op, *args)


if __name__ == "__main__":
    main(*sys.argv[1:])
