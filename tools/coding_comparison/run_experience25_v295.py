"""Launch the single experienced arm and compare official endpoints with the frozen v265 panel."""

from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fcntl
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_experience25_v295 import (
    ROOT,
    DEST,
    GEN,
    PLAN,
    V,
    OLD,
    read,
    identity,
    freeze_file,
)
from organization_pilot_v294 import save
import run_organization_pilot_v294 as pilot
from proworksim.software_fixed_organization_clone_v131 import clone_function
from run_offline_scorer_v096 import launch_spec


def bind(fn, **changes):
    return clone_function(fn, {**fn.__globals__, **changes})


INPUTS = DEST / "inputs"
CAMPAIGN_ARGS = []


def task(iid):
    return next(r for r in read(PLAN)["rows"] if r["instance_id"] == iid)


def packet(row):
    data = read(INPUTS / (row["instance_id"] + ".json"))
    if identity(data) != row["input_sha256"]:
        raise ValueError("Changed registered public input")
    return data


def observe(trail, pk, seed, arm):
    # This is a complete-task measurement. No nested fork is dispatched or captured.
    class FullTask(pilot.make_observer(trail, pk, seed, arm)):
        def after_event(self, *args):
            return None

    return FullTask


def worker(iid):
    p = read(PLAN)
    freeze_file(GEN / "blocks" / (iid + ".json"), dict(task=iid, cap=p["cash_ceiling"]))
    extra = {}
    if "frozen_case_bank" in p:
        bank = read(ROOT / p["frozen_case_bank"])
        if identity(bank) != p["frozen_case_identity"]:
            raise ValueError("Effective experience bank differs from registered revision")
        extra["cases"] = lambda: bank
    generate = bind(
        pilot.branch,
        V=V,
        GEN=GEN,
        ARMS=("OE",),
        freeze=lambda: p,
        row_for=task,
        eligible_opening=packet,
        opening_seed=bind(pilot.opening_seed, V=V),
        make_observer=observe,
        **extra,
    )
    generate(iid, "OE")


def invoke(cmd, iid, arm="OE"):
    command, env = launch_spec([str(Path(__file__).resolve()), *CAMPAIGN_ARGS, cmd, iid, arm])
    logs = GEN / "logs"
    logs.mkdir(exist_ok=True, parents=True)
    with (logs / (cmd + "-" + arm + "-" + iid + ".log")).open("ab") as stream:
        return subprocess.run(command, cwd=ROOT, env=env, stdout=stream, stderr=stream).returncode


def grade(iid):
    from run_experience_panel_v275 import score_branch

    def official(task_id, method):
        ref = (
            ROOT / "runs/coding-baselines-25-20261130/scores" / V / method / task_id / "score.json"
        )
        alt = (
            ROOT
            / "runs/coding-baselines-25-20261130/scores"
            / (V + "-bounded-r2")
            / method
            / task_id
            / "score.json"
        )
        if not ref.exists():
            invoke("official", task_id, method)
        value = (
            read(ref) if ref.exists() else dict(resolved=None, reason="Missing official receipt")
        )
        receipts = [str(ref.relative_to(ROOT))]
        if task_id == "pylint-dev__pylint-4970" and value.get("resolved") is None:
            if not alt.exists():
                invoke("official-r2", task_id, method)
            if alt.exists():
                value = read(alt)
                receipts.append(str(alt.relative_to(ROOT)))
        return dict(**value, receipt=receipts[-1], attempts=receipts)

    bind(score_branch, GEN=GEN, grade=official)(iid, "OE")


def snapshot():
    plan = read(PLAN)
    prior = {r["task"]: r for r in read(OLD / "results.json")["rows"]}
    rows = []
    money = Counter()
    with sqlite3.connect(f"file:{ROOT / plan['ledger']}?mode=ro", uri=True) as db:
        totals = {}
        for t, status, cnt, tok, nano in db.execute(
            "select task,status,count(*),sum(tokens),sum(amount) from calls where arm in (?,?) group by task,status",
            (V + "-OE", V + "-OE-opening"),
        ):
            totals.setdefault(t, {})[status] = dict(calls=cnt, tokens=tok, nano_yuan=nano)
            if status == "settled":
                money.update(tokens=tok, nano_yuan=nano, calls=cnt)
            elif status == "pending":
                money.update(pending=cnt, reserved=nano)
        shared = sum(
            row[0] or 0
            for row in db.execute(
                "select sum(amount) from calls where status in ('settled','pending')"
            )
        )
    for r in plan["rows"]:
        t = r["instance_id"]
        d = GEN / "OE" / t
        ended = d / "generation-status.json"
        scored = d / "endpoints.json"
        queue = GEN / "admission" / (t + ".json")
        status = (
            read(ended)["status"]
            if ended.exists()
            else "started"
            if (d / "started.json").exists()
            else "not_started"
        )
        if queue.exists() and status == "not_started":
            status = read(queue)["status"]
        if scored.exists():
            ep = read(scored)
        else:
            ep = {}
        rows.append(
            dict(
                task=t,
                repo=r["repo"],
                status=status,
                scored=scored.exists(),
                usage=totals.get(t, {}),
                historical=(
                    prior[t]["current"]
                    if "current" in prior[t]
                    else {k: prior[t]["endpoints"][k]["resolved"] for k in ("code", "delivery")}
                ),
                current={k: ep.get(k, {}).get("resolved") for k in ("code", "delivery")},
                receipt=str(scored.relative_to(ROOT)) if scored.exists() else None,
            )
        )
    endpoints = {}
    for k in ("code", "delivery"):
        c = Counter()
        for r in rows:
            old, new = r["historical"][k], r["current"][k]
            if type(new) != bool:
                c["unresolved_or_pending"] += 1
                continue
            c["passed" if new else "failed"] += 1
            c[
                "gain"
                if new and not old
                else "loss"
                if old and not new
                else "both_pass"
                if new
                else "both_fail"
            ] += 1
        un = c["unresolved_or_pending"]
        passed = c["passed"]
        base = sum(r["historical"][k] is True for r in rows)
        endpoints[k] = dict(
            counts=c,
            planned=25,
            historical_passed=base,
            rate=passed / 25 if not un else None,
            range=[passed / 25, (passed + un) / 25],
            net_percentage_points=(passed - base) * 4 if not un else None,
        )
    return dict(
        measured_at=time.time(),
        rows=rows,
        endpoints=endpoints,
        statuses=Counter(r["status"] for r in rows),
        scored=sum(r["scored"] for r in rows),
        physical=money,
        available_nano=plan["cash_ceiling"] - shared,
    )


def coordinate():
    p = read(PLAN)
    limits = p.get("dispatch", {})
    slots = limits.get("generation", 6)
    with (
        (GEN / "coordinator.lock").open("a") as guard,
        ThreadPoolExecutor(slots) as workers,
        ThreadPoolExecutor(limits.get("grading", 2)) as graders,
    ):
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pending = list(limits.get("order", p["pilot"]))
        start = time.monotonic()
        running = {}
        scores = {}
        errors = []
        while pending or running or scores:
            view = snapshot()
            left = view["available_nano"]
            active = 6 if left >= 40_000_000_000 else 3 if left >= 15_000_000_000 else 1
            if limits:
                ramp = limits["start_width"] * (
                    1 + int((time.monotonic() - start) / limits["start_seconds"])
                )
                active = min(slots, ramp)
                spent = {
                    r["task"]: sum(u["nano_yuan"] for u in r["usage"].values())
                    for r in view["rows"]
                }
                estimated = limits["estimated_nano"]
                projected = sum(max(0, estimated[t] - spent[t]) for t in running.values())
            while pending and len(running) < active:
                t = pending[0]
                root = GEN / "OE" / t
                if (root / "generation-status.json").exists():
                    pending.pop(0)
                    if (
                        read(root / "generation-status.json")["status"] == "closed"
                        and not (root / "endpoints.json").exists()
                    ):
                        scores[graders.submit(invoke, "score", t)] = t
                    continue
                if (root / "started.json").exists():
                    pending.pop(0)
                    errors.append(
                        dict(
                            task=t,
                            stage="generation",
                            reason="Prior physical attempt unclosed; no duplicate dispatch",
                        )
                    )
                    continue
                if left <= 0:
                    if running:
                        break
                    pending.pop(0)
                    freeze_file(GEN / "admission" / (t + ".json"), dict(status="cash_not_started"))
                    continue
                if limits:
                    if running and projected + estimated[t] > left:
                        break
                    projected += estimated[t]
                pending.pop(0)
                running[workers.submit(invoke, "worker", t)] = t
            if not running and not scores:
                continue
            done, _ = wait(
                [*running, *scores],
                timeout=5 if limits and active < slots else 30,
                return_when=FIRST_COMPLETED,
            )
            for fut in done:
                is_gen = fut in running
                t = (running if is_gen else scores).pop(fut)
                try:
                    code = fut.result()
                except Exception as exc:
                    errors.append(dict(task=t, error=repr(exc)))
                    continue
                d = GEN / "OE" / t
                f = d / "generation-status.json" if is_gen else d / "endpoints.json"
                if code or not f.is_file():
                    errors.append(
                        dict(
                            task=t,
                            stage="generation" if is_gen else "scoring",
                            exit=code,
                            missing=not f.is_file(),
                        )
                    )
                if is_gen and f.is_file() and read(f)["status"] == "closed":
                    scores[graders.submit(invoke, "score", t)] = t
            save(GEN / "live-summary.json", snapshot())
            save(GEN / "queue-exceptions.json", errors)
        save(DEST / "results.json", snapshot())
        save(DEST / "queue-exceptions.json", errors)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] in (["--v297"], ["--v299"]):
        CAMPAIGN_ARGS = args[:1]
        args = args[1:]
        OLD = DEST
        if CAMPAIGN_ARGS == ["--v299"]:
            OLD = ROOT / "artifacts/osa-original25-online-v297"
        V = "osa-original25-online-" + CAMPAIGN_ARGS[0][2:]
        DEST = ROOT / "artifacts" / V
        PLAN = DEST / "protocol.json"
        GEN = GEN.parent / V
    cmd, *args = args
    if cmd == "go":
        coordinate()
    elif cmd == "worker":
        worker(args[0])
    elif cmd == "score":
        grade(args[0])
    elif cmd in ("official", "official-r2"):
        from score_verified25 import score

        iid, arm = args
        retry = cmd == "official-r2"
        if retry and iid != "pylint-dev__pylint-4970":
            raise ValueError("Outside registered scorer repair")
        revision = V + "-bounded-r2" if retry else V
        ref = (
            ROOT / "runs/coding-baselines-25-20261130/scores" / revision / arm / iid / "score.json"
        )
        if not ref.exists():
            score(iid, arm, revision, V, bounded_pylint_retry=retry, frozen_panel=PLAN)
    elif cmd == "status":
        s = snapshot()
        print({k: v for k, v in s.items() if k != "rows"})
    else:
        raise SystemExit("Unknown command")
