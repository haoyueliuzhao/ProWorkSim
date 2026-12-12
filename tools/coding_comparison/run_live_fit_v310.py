"""Prospective six-task dynamic-only replication. Frozen v309 openings, fresh workers."""

from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import fcntl
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_adaptive_v309 as r
from run_adaptive_v309 import old, batch, pilot, CASH, CAP, RESERVE
from proworksim import software_live_fit_v310 as live
from proworksim import software_organization_fit_v310 as access

V = "osa-live-fit-v310"
DEST, GEN = r.DEST.with_name(V), r.GEN.with_name(V)
PLAN = DEST / "protocol.json"
ARM = live.DYNAMIC
# Xarray first, then the original panel order. Never substitute tasks.
TASKS = (r.TASKS[3], *[i for i in r.TASKS if i != r.TASKS[3]])
PAUSE = GEN / "PAUSE"
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)
observer = old.bind(r.observer, policy=live)


class Account(r.Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("v310 paused")
        super().reserve(slot, rid, upper)


def sources():
    folder = Path(__file__).parent
    package = Path(live.__file__).parent
    return {
        **r.check_sources(),
        **{
            p.name: old.digest(p)
            for p in [
                Path(__file__),
                folder / "check_live_fit_v310.py",
                folder / "rescore_sphinx_v309.py",
                folder / "score_verified25.py",
                Path(access.__file__),
                Path(live.__file__),
                package / "software_organization_world_v212.py",
                package / "software_organization_patch_v262.py",
            ]
        },
    }


def protocol():
    orig = old.read(r.PLAN)
    checks = old.read(DEST / "checks.json")
    if checks["sources"] != sources() or checks["api_calls"] or not checks["sdk"]:
        raise ValueError("Unqualified SDK")
    if orig["cash_ceiling"] != CAP or orig["ledger"] != str(CASH.relative_to(old.ROOT)):
        raise ValueError("Cash binding changed")
    plan = dict(
        pilot=list(TASKS),
        rows=orig["rows"],
        arms=[ARM],
        ledger=orig["ledger"],
        cash_ceiling=CAP,
        reserve=RESERVE,
        workers=4,
        graders=2,
        team_tokens=orig["team_tokens"],
        model=orig["model"],
        thinking=False,
        experience=False,
        cn=False,
        technical_guidance=False,
        sources=sources(),
        checks=old.digest(DEST / "checks.json"),
        original=old.digest(r.PLAN),
        prompts={**orig["prompts"], "mid": live.UPDATE},
        openings={},
        controls=old.digest(r.DEST / "controls.json"),
        sphinx_revision=old.digest(r.DEST / "fixture-rescore.json"),
        scoring="v309 pinned scoring, including the controlled Sphinx fixture isolation",
        design="One fresh full Dynamic episode per original task. Reuse opening graph and debit its logical tokens once per episode. No new planning charge. Include KEEP, error and budget stops. Historical paired comparison, not randomized.",
        accounting="Existing cumulative CNY 300. Admit one task at CNY 10 estimated cost, rolling, active estimate net of spend. Each real request requires cash and token reservation.",
    )
    for row in orig["rows"]:
        iid = row["instance_id"]
        pk = r.packet(row)
        if old.identity(pk) != orig["packet_hashes"][iid]:
            raise ValueError("Unfrozen input")
        op = r.opening(None, row, ARM, pk, None, [])
        plan["openings"][iid] = dict(
            graph=old.identity(op["graph"]),
            tokens=op["tokens"],
            sha256=old.digest(r.DEST / "openings" / (iid + ".json")),
        )
    return plan


def run(p):
    with (CASH.parent / "queue.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = {i: {ARM: dict(status="waiting")} for i in TASKS}
        waiting = list(TASKS)
        jobs = {}
        scores = {}

        def save():
            old.save(GEN / "queue.json", report)

        def admit(i):
            with batch.db(CASH) as db:
                db.execute("begin immediate")
                spent = dict(
                    db.execute(
                        "select task,sum(amount) from calls where arm=? and status in ('settled','pending') group by task",
                        (V + "-" + ARM,),
                    )
                )
                used = db.execute(
                    "select sum(amount) from calls where status in ('settled','pending')"
                ).fetchone()[0]
                held = sum(max(0, RESERVE - spent.get(t, 0)) for t in jobs.values())
                if used + held + RESERVE > CAP:
                    return False
                b = GEN / "blocks" / (i + ".json")
                if not b.exists():
                    old.freeze_file(b, dict(cap=CAP, task=i, arms=[ARM], reserved=RESERVE))
                return True

        with (
            ThreadPoolExecutor(p["workers"]) as pool,
            ThreadPoolExecutor(p["graders"]) as grade_pool,
        ):
            while waiting or jobs or scores:
                while waiting and len(jobs) < p["workers"] and not PAUSE.exists():
                    t = waiting[0]
                    if not (GEN / ARM / t / "started.json").exists() and not admit(t):
                        break
                    waiting.pop(0)
                    jobs[pool.submit(execute, t, ARM)] = t
                    report[t][ARM]["status"] = "running"
                    save()
                if not jobs and not scores:
                    for i in waiting:
                        report[i][ARM]["status"] = (
                            "paused" if PAUSE.exists() else "not_admitted_cash"
                        )
                    break
                for future in wait([*jobs, *scores], return_when=FIRST_COMPLETED).done:
                    value = str(future.exception() or future.result())
                    if future in jobs:
                        i = jobs.pop(future)
                        report[i][ARM]["status"] = value
                        if (
                            not PAUSE.exists()
                            and (GEN / ARM / i / "episode/candidate-lock.json").exists()
                        ):
                            scores[grade_pool.submit(grade, i, ARM)] = i
                    else:
                        i = scores.pop(future)
                        row = report[i][ARM]
                        end = (
                            old.read(GEN / ARM / i / "endpoints.json")
                            if (GEN / ARM / i / "endpoints.json").exists()
                            else {}
                        )
                        row["score"] = value
                        for k in ("code", "delivery"):
                            row[k] = (
                                end.get(k, {}).get("resolved")
                                if row["status"] == "closed"
                                else None
                            )
                        if any(row[k] is None for k in ("code", "delivery")):
                            row["score"] = "unresolved: " + value
                    save()
        save()
        old.save(DEST / "queue.json", report)


def main():
    cmd, *args = sys.argv[1:]
    p = protocol()
    if cmd == "freeze":
        for sub in ("logs", "scratch", "blocks"):
            (GEN / sub).mkdir(parents=True, exist_ok=True)
        old.freeze_file(PLAN, p)
        return
    if old.read(PLAN) != p:
        raise ValueError("Protocol drift")
    if cmd == "go":
        return run(p)
    iid, arm = args
    if iid not in TASKS or arm.removesuffix("-delivery") != ARM:
        raise ValueError("Unknown task")

    def row_for(i):
        return next(row for row in p["rows"] if row["instance_id"] == i)

    if cmd == "worker" and arm == ARM and not PAUSE.exists():
        team = live.Strategy(True)
        spec = r.scope(iid)
        branch = old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            TEAM=p["team_tokens"],
            ARMS=[ARM],
            freeze=lambda: p,
            row_for=row_for,
            eligible_opening=r.packet,
            opening_seed=r.opening,
            make_observer=observer,
            Meter=Account,
            former=r.base.runtime(team, spec),
            disposition_wire=lambda wire, phase, state, ask, log: r.transport.send(
                ask, wire, phase
            ),
        )
        return branch(
            iid,
            arm,
            workflow_module=live.workflow(team, spec),
            experience=False,
            dynamic_override=True,
        )
    if cmd == "score":
        return old.bind(pilot.score, GEN=GEN, V=V, row_for=row_for, invoke=invoke)(iid, arm)
    if cmd == "official":
        import score_verified25 as grader
        import rescore_sphinx_v309 as fixture

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            if iid == fixture.TASK:
                with patch.object(grader, "make_test_spec", fixture.spec_with_isolation):
                    return grader.score(iid, arm, V, V, frozen_panel=PLAN)
            return grader.score(iid, arm, V, V, frozen_panel=PLAN)
        return
    raise ValueError("Unsupported operation")


if __name__ == "__main__":
    main()
