"""Independent, once-only recovery of a v333r1 locate_work KeyError. Keep original grading policy."""

import json
import os
import sys
from pathlib import Path
from hashlib import sha256
from types import SimpleNamespace

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
ROOT = HERE.parents[2]
WORK = ROOT / "runs/local-v333r2"
ART = ROOT / "artifacts/local-v333r2"
PARENT = WORK.with_name("local-v333r1") / "generation/Q-D"
BASE = ART.with_name("local-v333r1") / "protocol.json"
PLAN = ART / "plan.json"
V = "osa-local-v333r1"
GEN = WORK / "generation" / V


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def eligible(task):
    if task not in read(BASE)["pilot"]:
        return
    prev = PARENT / task
    status = prev / "generation-status.json"
    if not status.exists():
        return
    s = read(status)
    if (
        s["status"] != "technical_unknown"
        or s.get("termination")
        or (prev / "endpoints.json").exists()
    ):
        return
    ep = prev / "episode"
    boundary = ep / "boundary.json"
    if not boundary.exists():
        return
    steps = read(boundary)["outcomes"]
    if not steps:
        return
    last = steps[-1]
    err = (last.get("response") or {}).get("error") or {}
    if (
        last.get("status") != "environment_error"
        or (last.get("decision") or {}).get("action") != "locate_work"
        or err.get("message") != "'work'"
        or (err.get("rejection") or {}).get("code") != "implementation_exception"
    ):
        return
    cleanup = read(ep / "actor/cleanup.json")
    if (
        not cleanup["owned_actor_removed"]
        or cleanup["transport_errors"]
        or cleanup["other_objects_touched"]
    ):
        return
    calls = read(prev / "local-calls.json")
    if (
        not calls
        or sum(c["total_tokens"] for c in calls) + s["inherited_tokens"] != s["logical_tokens"]
    ):
        return
    return dict(
        task=task,
        status_sha=digest(status),
        boundary_sha=digest(boundary),
        old_tokens=s["logical_tokens"],
        prior_calls=len(calls),
        opportunity=len(steps),
        old_inference=sum(c["total_tokens"] for c in calls),
    )


def freeze():
    ART.mkdir(exist_ok=True)
    paths = [
        HERE,
        HERE.with_name("queue_local_v333r2.py"),
        HERE.with_name("check_navigation_v333.py"),
        ROOT / "src/proworksim/software_project_relations_v217.py",
        ROOT / "src/proworksim/software_project_relations_v223_1.py",
        BASE,
        BASE.with_name("navigation-control.json"),
    ]
    p = dict(
        scope="Only original v333r1 technical_unknown ending in locate_work implementation_exception for missing work. No normal completions. One independent attempt per eligible task. No changes to original records.",
        candidates=read(BASE)["pilot"],
        controls=read(BASE.with_name("navigation-control.json"))["terminal"],
        sources={str(k.relative_to(ROOT)): digest(k) for k in paths},
    )
    assert p["controls"] == "DELIVERED"
    with PLAN.open("x") as f:
        json.dump(p, f, indent=2)


def verify():
    for k, v in read(PLAN)["sources"].items():
        if digest(ROOT / k) != v:
            raise RuntimeError("Recovery source drift: " + k)
    for name, h in read(BASE)["sources"].items():
        if not any(
            p.is_file() and digest(p) == h
            for p in [
                HERE.parent / name,
                HERE.parents[1] / name,
                ROOT / "src/proworksim" / name,
                BASE.parent / name,
                ROOT / "artifacts/coding-surface-r4" / name,
            ]
        ):
            raise RuntimeError("Parent source drift: " + name)


def main():
    os.umask(0o077)
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        freeze()
    verify()
    if cmd in ("freeze", "verify"):
        print([x for iid in read(PLAN)["candidates"] if (x := eligible(iid))])
        return
    if cmd == "probe":
        import check_thinking_v326 as probe
        import local_inference_v318 as local
        import local_tools_v320 as policy

        policy.install(local, 0, max_replicas=4)
        local.VERSION = WORK.name
        local.WORK = WORK
        local.ROUTES = {"Q-A": (None, "Q")}
        local.configure("Q")
        replica = int(args[0])
        folder = WORK / f"runtime-Q-{replica}" / "thinking-probe"
        folder.mkdir()
        # Use the parent model configuration and a separate physical socket.
        local.VERSION = "local-v333r1"
        result = probe.trial(replica, folder)
        local.dump(folder / "result.json", result)
        assert result["enabled"] and result["observed"] and result["tool_ok"]
        return
    task, arm = args
    if arm not in {"Q-D", "Q-D-delivery"} or task not in read(PLAN)["candidates"]:
        raise ValueError("Unregistered cell")
    entry = read(WORK / "admitted" / (task + ".json"))
    if entry["original"] != eligible(task):
        raise RuntimeError("Original receipt mismatch")
    from run_local_v323 import configure

    run = configure("v333r1")
    if cmd == "worker" and arm == "Q-D":
        run.local.WORK = WORK
        run.local.REPLICA = entry["replica"]

        class Meter(run.local.Meter):
            def __init__(self, *a):
                super().__init__(*a)
                self.slot = f"local-v333r2:Q-D:{task}"

        mapping = SimpleNamespace(**{**vars(run.local), "Meter": Meter})
        run.old.bind(run.generate, GEN=GEN, local=mapping)(task, arm)
        return
    if cmd not in ("score", "official"):
        raise ValueError(cmd)
    import score_verified25
    from batch_local_v318 import invoke

    score_verified25.RUN = WORK
    call = run.old.bind(invoke, GEN=GEN, RUNNER=HERE)
    run.old.bind(run.score, GEN=GEN, invoke=call, PLAN=BASE, V=V)()


if __name__ == "__main__":
    main()
