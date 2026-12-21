"""v354 online admission. First natural review only; no task-score inference."""

# ruff: noqa: E402
import os
import sys
import json
import time
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
import native_v353 as base
from native_v353 import pilot, read, write, digest
from check_v353r1 import public
from proworksim_coding.model import Local
from proworksim_coding.graph_window import GraphWindow, initialize
from proworksim_coding.flow_runtime import opening, restore
from proworksim_coding.temporal import Timeline
from proworksim_coding.continuation import resume
from proworksim_coding.decision_contract import decide, VERSION, digest as fingerprint

PROFILE = "v354a"
ART = ROOT / "artifacts/local-v354a"
PLAN = ART / "protocol.json"
IPC = ROOT / "runs" / "a4"
LIFE = 10800


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    spec = read(base.PLAN)
    roots = spec["tasks"]
    assert len(roots) == 12 and set(roots[:4]) == {
        p.name for p in (ROOT / "runs/local-v353/opening/320").iterdir() if p.is_dir()
    }
    assert read(ROOT / "artifacts/local-v354r/grammar.json")["G11"]["two_calls"]
    assert (
        read(ROOT / "artifacts/local-v354r/sdk.json")["results"]["join_and_prioritize"]["first"]
        == "C"
    )
    files = [
        HERE,
        base.PANEL,
        base.CONTROLS,
        base.PLAN,
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
    ]
    files.extend(
        HERE.with_name(s + ".py")
        for s in (
            "check_v353r1",
            "native_v339",
            "native_v340",
            "native_v347",
            "native_v353",
            "prepare_v353",
            "serve_local_v318",
            "submission_parser_v320",
            "queue_local_v326",
            "peer_trial_v326",
        )
    )
    for k in roots:
        public(k)
    ART.mkdir(exist_ok=True)
    write(
        PLAN,
        dict(
            version=VERSION,
            seed=354,
            model=spec["model"],
            revision=spec["revision"],
            thinking=True,
            context=131072,
            team_tokens=5000000,
            osa_output=6144,
            worker_output=32768,
            jobs=[[k, "prefix" if j < 4 else "opening"] for j, k in enumerate(roots)],
            pre_review_actions=16,
            post_review_actions=4,
            cut="at first idle batch boundary at or above cap; natural review only, keep early endings",
            design="New model openings for all 12 historical tasks. First four v353 fallback tasks use real SDK workers. Independent G01 and G10 decisions on copies of first G11 review, same evidence and budget. Execute only G11. No grading, no experience, no automatic resampling.",
            files={str(p.relative_to(ROOT)): digest(p) for p in files},
        ),
    )


def reviews(events):
    return [
        dict(
            stage=e["snapshot"]["stage"],
            attempt=e["attempt"],
            status=e["status"],
            error=e.get("reason"),
            operations=e.get("decision", {}).get("operations"),
            dims=e.get("decision", {}).get("dims"),
            tokens=e["tokens"],
            request=e["request"],
        )
        for e in events
        if e["event_type"] == "assessment"
    ]


def probe(t, facts, arm, model):
    start = len(t.events)
    t.task["factor"] = arm
    dest = model.folder.parent / arm
    dest.mkdir()
    shadow = Local(model.path, dest, facts["remaining"], model.model, model.seed)
    shadow.audit_contract = True
    try:
        decision = decide(t, shadow, facts)
        if decision:
            GraphWindow("O", dest).apply(t, decision)
        write(dest / "events.json", t.events[start:])
        return dict(
            arm=arm, accepted=bool(decision), tokens=shadow.used, calls=reviews(t.events[start:])
        )
    except Exception as err:
        return dict(
            arm=arm, error=repr(err)[:320], tokens=shadow.used, calls=reviews(t.events[start:])
        )


class ProbeEnd(Exception):
    pass


def actions(t):
    return sum(len(v) for v in t.cost.values())


class Online(Local):
    parent = None
    audit_contract = True
    fit_history = True
    compared = None

    def __call__(self, member, wire):
        if member != "OSA" or self.parent is None or self.compared is not None:
            return super().__call__(member, wire)
        t = self.parent
        state = json.loads(wire["messages"][1]["content"])
        assert state["remaining"] == self.remaining
        self.compared = dict(
            state_hash=fingerprint(state),
            remaining=self.remaining,
            actions=actions(t),
            event=len(t.events),
        )
        with ThreadPoolExecutor(2) as pool:
            others = [pool.submit(probe, deepcopy(t), state, arm, self) for arm in ("G01", "G10")]
            result = super().__call__(member, wire)
            self.compared["shadows"] = [f.result() for f in others]
        write(self.folder.parent / "review.json", self.compared)
        return result


class PilotWindow(GraphWindow):
    def __init__(self, folder, plan):
        super().__init__("O", folder)
        self.plan = plan

    def assess(self, t, model):
        if model.compared is not None:
            if actions(t) >= model.compared["actions"] + self.plan["post_review_actions"]:
                raise ProbeEnd("after_review")
            return
        if actions(t) >= self.plan["pre_review_actions"]:
            raise ProbeEnd("without_review")
        super().assess(t, model)


def run(iid, key, slot, plan):
    path = pilot.WORK / "generation" / key / iid
    path.mkdir(parents=True, exist_ok=False)
    sock = pilot.WORK / f"runtime-Q-{slot}/inference.sock"
    task = dict(public(iid), contract_v354=True)
    model = Online(sock, path / "start", plan["team_tokens"], plan["model"], plan["seed"])
    if key == "prefix":
        point = opening(task, model, model.folder)
        t, states, mail = restore(point)
        assert model.remaining == point["remaining"]
    else:
        model.folder.mkdir()
        t = Timeline(dict(task, flow=True, verification=True, unified=True, arm="O"))
        t.clock = time.time()
        initialize(t, model, "O")
    out = dict(
        task=iid,
        scope=key,
        opening_calls=reviews(t.events),
        members=len(t.package),
        opening_tokens=model.used,
        fallback=any(e["event_type"] == "opening_fallback" for e in t.events),
        graph=t.plan,
    )
    write(path / "opening.json", out)
    if key == "prefix":
        t.task["factor"] = "G11"
        model.parent = t
        model.folder = path / "G11"
        w = PilotWindow(model.folder, plan)
        w.restored_windows = set(map(tuple, point["windows"]))
        w.restored_notices = deepcopy(point["notices"])
        w.focal = deepcopy(point["focus"])
        start = len(t.events)
        try:
            report = resume(t, states, mail, model, model.folder, coordinator=w)
            stop = report["delivery_status"]
        except ProbeEnd as e:
            stop = str(e)
        finally:
            write(path / "events.json", t.events)
        out.update(
            stop=stop,
            actions=actions(t),
            review=model.compared,
            online_calls=reviews(t.events[start:]),
            main_tokens=model.used,
            commits=[
                dict(event=e["event_id"], status=e["status"], ops=e["operations"], order=e["order"])
                for e in t.events[start:]
                if e["event_type"] == "graph_commit"
            ],
            commit_errors=[
                e["reason"] for e in t.events[start:] if e["event_type"] == "commit_failed"
            ],
        )
    write(path / "result.json", out)


def finish(plan):
    cases = []
    for iid, key in plan["jobs"]:
        p = pilot.WORK / "generation" / key / iid / "result.json"
        cases.append(read(p) if p.exists() else dict(task=iid, status="missing"))
    write(pilot.WORK / "summary.json", cases)
    pilot.log("finished", unknown=sum(r.get("status") == "missing" for r in cases))


def main(op, *args):
    if os.getuid() == 0:
        raise PermissionError()
    os.umask(0o077)
    base.configure(PROFILE, HERE)
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    for rel, sha in plan["files"].items():
        if digest(ROOT / rel) != sha:
            raise ValueError(rel)
    if op == "launch":
        pilot.WORK.mkdir(mode=0o700)
        (pilot.WORK / "generation").mkdir()
        (ROOT / "runs" / pilot.LABEL).symlink_to(pilot.WORK, target_is_directory=True)
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        print(
            pilot.host.unit_start(
                pilot.UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue"], 1000, 48, LIFE
            )
        )
    elif op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("socket namespace")
        return base.serve("v353", *args)
    elif op == "queue":
        with (pilot.WORK / "started").open("x"):
            pilot.queue(
                plan, admission=base.admission, decision_summary=finish, lifetime=LIFE - 300
            )
    elif op == "generate" and list(args[:2]) in plan["jobs"]:
        run(*args, plan)
    else:
        raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
