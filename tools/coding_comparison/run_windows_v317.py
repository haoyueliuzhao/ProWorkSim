"""Fixed pairs with one shared four-action SDK checkpoint. No cross-arm repair or resampling."""

import sys
import fcntl
import time
import shutil
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_windows_v314 as prev
import score_windows_v314 as scorer
import prepare_v317 as intake
from prepare_v317 import GEN, DEST, TASKS, ARMS, V, PANEL, old
from proworksim import software_team_v316 as team
from run_windows_v314 import ledger, CASH, TEAM, PREFIX

PLAN = DEST / "protocol.json"
CHECK = DEST.with_name("osa-context-v316") / "checks.json"
OPEN = 755_394_372_880
CAP = 834_211_966_080
ESTIMATE = 10_000_000_000
SOURCES = [
    Path(__file__),
    Path(intake.__file__),
    Path(team.__file__),
    Path(team.last.__file__),
    Path(team.ctx.__file__),
    Path(prev.__file__),
    Path(scorer.__file__),
    Path(prev.sdk.__file__),
    Path(__file__).with_name("score_verified25.py"),
    Path(__file__).with_name("verified25_grader_fixtures.py"),
]
PAUSE = GEN / "PAUSE"
ROWS = {r["instance_id"]: r for r in old.read(PANEL)["rows"]}
SCOPE = intake.scopes()


def packet(i):
    pk = old.read(DEST / "inputs" / (i + ".json"))
    if old.identity(pk) != ROWS[i]["input_sha256"]:
        raise ValueError("input drift")
    return dict(pk, team_tokens=TEAM)


def protocol():
    c = old.read(CHECK)
    if not c["passed"] or c["source"] != old.digest(Path(team.__file__)):
        raise ValueError("v316 not validated")
    return dict(
        version=V,
        rows=list(ROWS.values()),
        sources={p.name: old.digest(p) for p in SOURCES},
        checks=old.digest(CHECK),
        cash=dict(
            ledger=str(CASH.relative_to(old.ROOT)),
            opening=OPEN,
            ceiling=CAP,
            available=CAP - OPEN,
            estimate_per_four=ESTIMATE,
            unit="nanoyuan",
        ),
        arms=dict(
            A="ordinary", B="independent reasoning prompt", C="separated evidence view", D="both"
        ),
        team_tokens=TEAM,
        cut_after=4,
        model="deepseek-flash",
        thinking=False,
        admission="Gold must resolve and empty must fail before each block. Admit all four or none. A block estimate is not a guaranteed cost. The shared cap is enforced per request.",
        fixed_openings={i: prev.prev.r.base.graph(packet(i)) for i in TASKS},
        behavior_scope=SCOPE,
        prompts=dict(
            core=team.CORE,
            common=team.COMMON,
            initial=team.PREFIX,
            independent=team.INDEPENDENT,
            ordinary=team.ctx.GENERIC,
            summary=team.SUMMARY,
        ),
        primary="A new source-backed peer finding shown to the owner before a corresponding change, with corroborated use. Review relative to owner knowledge at that step; unclear is unknown.",
        outcomes=[
            "independent first observation",
            "novel evidence",
            "distinct hypothesis",
            "discriminating check",
            "adoption",
            "repair modification",
            "final version validation",
            "code",
            "delivery",
            "actual token and cost",
        ],
        comparisons=["D-A", "B-A", "C-A", "D-B", "D-C"],
        scope="Fixed two workers. No mid-task OSA, learning, training or technical advice. Development sample. Never count a channel request as delivery or later action alone as proof of adoption.",
    )


def qualified(task):
    for arm, want in [("gold", True), ("empty", False)]:
        path = GEN.parents[1] / "scores" / V / arm / task / "score.json"
        if not path.is_file():
            return False
        if old.read(path)["resolved"] is not want:
            return False
    return True


class Account(prev.Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("Paused")
        return super().reserve(slot, rid, upper)


def block_path(i):
    return GEN / "blocks" / (i + ".json")


def run(i, arm, plan):
    if not qualified(i) or old.read(block_path(i))["protocol"] != old.digest(PLAN):
        raise ValueError("Block not admitted")
    if arm != PREFIX:
        cp = GEN / PREFIX / i / "episode"
        b = old.read(cp / "boundary-v314.json")
        status = old.read(cp.parent / "generation-status.json")
        if (
            arm not in ARMS
            or b["step"] != 4
            or status["status"] != "captured"
            or b["tokens"] != status["actual_usage"]["settled"]["tokens"]
        ):
            raise ValueError("prefix mismatch")

    def view(strategy, spec, label):
        return team.workflow(strategy, spec, arm)

    ctx = SimpleNamespace(**{**vars(prev.ctx), "workflow": view, "Strategy": team.Strategy})
    observe = old.bind(prev.observer, V=V, CONTROLS={})
    old.bind(
        prev.run,
        V=V,
        GEN=GEN,
        PAUSE=PAUSE,
        CONTROLS={},
        Account=Account,
        ROWS=ROWS,
        CAP=CAP,
        packet=packet,
        ctx=ctx,
        observer=observe,
        SOURCE=dict(behavior_scope=SCOPE),
    )(i, arm, plan)


invoke = old.bind(prev.prev.batch.invoke, __file__=__file__, GEN=GEN)
grade = old.bind(prev.prev.batch.grade, invoke=invoke, GEN=GEN)
score = old.bind(scorer.run, TASKS=TASKS, V=V, GEN=GEN, PLAN=PLAN, ROWS=ROWS, invoke=invoke)
dispatch = old.bind(prev.dispatch, __file__=__file__, GEN=GEN, PAUSE=PAUSE)


def capacity():
    mem = int(
        next(
            line.split()[1]
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemAvailable:")
        )
    )
    return (
        mem > 112 * 1024**2
        and float(Path("/proc/loadavg").read_text().split()[0]) < 144
        and shutil.disk_usage(GEN).free > 128 * 1024**3
        and shutil.disk_usage(old.ROOT).free > 100 * 1024**3
    )


def queue():
    (GEN / "blocks").mkdir(exist_ok=True)
    (GEN / "logs").mkdir(exist_ok=True)
    queue_file = GEN / "queue.json"
    with (
        (CASH.parent / "queue.lock").open("a") as lock,
        ThreadPoolExecutor(24) as models,
        ThreadPoolExecutor(4) as grades,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        live = {}
        scores = {}
        status = {}

        def submit(task, arm):
            live[models.submit(dispatch, task, arm)] = task, arm

        def add(task):
            path = block_path(task)
            old.freeze_file(
                path, dict(task=task, arms=list(ARMS), estimate=ESTIMATE, protocol=old.digest(PLAN))
            )
            status[task] = {}
            submit(task, PREFIX)

        start = time.monotonic()
        while True:
            for pool, label in [(live, "generated"), (scores, "score")]:
                for fut in list(pool):
                    if not fut.done():
                        continue
                    i, a = pool.pop(fut)
                    value = repr(fut.exception()) if fut.exception() else fut.result()
                    print(label, i, a, value, flush=True)
                    status[i].setdefault(a, {})[label] = value
                    if pool is live and not PAUSE.exists():
                        if a == PREFIX and value == "captured":
                            for b in ARMS:
                                submit(i, b)
                        elif value == "closed" and a in ARMS:
                            scores[grades.submit(grade, i, a)] = (i, a)
            used, held = ledger()
            active = {i for i, _ in live.values()}
            remaining = CAP - used - held
            ready = [i for i in TASKS if i not in status and qualified(i)]
            if not PAUSE.exists() and capacity():
                for i in ready:
                    if len(active) >= 6:
                        break
                    if not block_path(i).exists() and remaining < (len(active) + 1) * ESTIMATE:
                        continue
                    add(i)
                    active.add(i)
            controls_done = (DEST / "controls.json").exists()
            waiting = not controls_done and time.monotonic() - start < 7200
            done = (
                not live
                and not scores
                and (PAUSE.exists() or remaining < ESTIMATE or (not ready and not waiting))
            )
            old.save(
                queue_file,
                dict(
                    complete=done,
                    used=used - OPEN,
                    held=held,
                    balance=remaining,
                    active=list(sorted(active)),
                    grading=list(scores.values()),
                    admitted=status,
                    not_started=[i for i in TASKS if i not in status],
                    controls_done=controls_done,
                ),
            )
            if done:
                break
            time.sleep(5)


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        if ledger() != (OPEN, 0) or list(ROWS) != TASKS:
            raise ValueError("unexpected ledger or panel")
        old.freeze_file(PLAN, protocol())
    else:
        plan = old.read(PLAN)
        if plan != protocol():
            raise ValueError("protocol changed")
        if cmd == "worker":
            run(*args, plan)
        elif cmd in ("score", "official"):
            score()
        elif cmd == "queue":
            queue()
        else:
            raise ValueError(cmd)
