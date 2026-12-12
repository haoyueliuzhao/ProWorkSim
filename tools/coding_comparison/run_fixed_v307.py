"""Four fixed-graph conditions per task, isolated attempts and asynchronous grading."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import subprocess
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_v307 import ARMS, CASH, DEST, GEN, PANEL, PLAN, TASKS, V, old, pilot, prior
from proworksim import software_fixed_pair_v307 as mod
from initial_budget_v266 import db
from run_offline_scorer_v096 import launch_spec

CAP = 200_000_000_000
RESERVE = 10_000_000_000


def protocol():
    p = old.read(PANEL)
    sdk = old.read(DEST / "sdk.json")
    if (
        sdk["panel"] != old.digest(PANEL)
        or sdk["module"] != old.digest(Path(mod.__file__))
        or sdk["paired_replays"] != 8
        or not sdk["same_graph_and_tools"]
    ):
        raise ValueError("SDK or source mismatch")
    if p["pilot"] != list(TASKS) or p["arms"] != ARMS:
        raise ValueError("Panel mismatch")
    checks = {
        (r["task"], r["control"]): (r["result"] or {}).get("resolved")
        for r in old.read(DEST / "controls.json")
    }
    if any(
        checks.get((i, m)) is not value
        for i in TASKS
        for m, value in [("gold", True), ("empty", False)]
    ):
        raise ValueError("Control mismatch")
    return dict(
        **p,
        model="deepseek-flash",
        thinking=False,
        team_tokens=5_000_000,
        ledger=str(CASH.relative_to(old.ROOT)),
        cash_ceiling=CAP,
        reserve=RESERVE,
        workers=16,
        graders=3,
        source=sdk["module"],
        runner=old.digest(Path(__file__)),
        midtask_osa=False,
        online_retrieval=False,
        cn=False,
        arms_design=dict(
            A="common / T1", B="role / T1", C="common / evidence view", D="role / evidence view"
        ),
        prompts=dict(
            common=mod.COMMON,
            build=mod.BUILD,
            probe=mod.PROBE,
            view=mod.CONTEXT,
            summary=mod.SUMMARY,
        ),
        primary="Peer provides distinct supported evidence before the owner's corresponding solution or check and it is linked to a later change, test or documented resolution. Manual chronology review; unresolved when ambiguous.",
        secondary=[
            "first independent source investigation",
            "alternative explanations and behavior coverage",
            "independent products and integration direction",
            "duplicate inspection, verification and edit costs",
            "official code and verified active submission",
            "actual input, output and cost",
        ],
        repetition="Exact same actor/source and normalized test, or same actor/source read/query with identical arguments. Cross-member overlaps separate. Full associated calls are exposure, not avoidable cost.",
        effects="Per task: prompt (B+D-A-C)/2, context (C+D-A-B)/2, interaction D-B-C+A. No extension or selection by interim scores.",
    )


def opening(root, row, arm, pk, account, bank):
    g = old.read(DEST / "graphs" / (row["instance_id"] + ".json"))
    if old.identity(g) != row["graph_sha256"] or bank:
        raise ValueError("Changed graph or memory")
    return dict(status="fixed", graph=g, tokens=0)


def observer(trail, pk, seed, arm):
    return prior.team.observer(trail, pk, seed, "K")


def invoke(part, iid, arm):
    cmd, env = launch_spec([str(Path(__file__).resolve()), part, iid, arm])
    scratch = GEN / "scratch"
    scratch.mkdir(exist_ok=True)
    env["TMPDIR"] = str(scratch)
    with (GEN / "logs" / f"{part}-{arm}-{iid}.log").open("ab") as log:
        return subprocess.run(cmd, env=env, cwd=old.ROOT, stdout=log, stderr=log).returncode


def admit(p):
    with db(CASH) as conn:
        conn.execute("BEGIN IMMEDIATE")
        used = conn.execute(
            "select coalesce(sum(amount),0) from calls where status in ('settled','pending')"
        ).fetchone()[0]
        tasks = []
        for iid in TASKS:
            b = GEN / "blocks" / (iid + ".json")
            if not b.exists():
                if used + RESERVE > p["cash_ceiling"]:
                    continue
                old.freeze_file(b, dict(task=iid, reserved=RESERVE, cap=CAP, arms=ARMS))
            if any(not (GEN / a / iid / "generation-status.json").exists() for a in ARMS):
                used += RESERVE
            tasks.append(iid)
        return tasks


def grade(iid, arm):
    path = GEN / arm / iid
    if (path / "endpoints.json").exists():
        return "already_scored"
    if not (path / "episode/candidate-lock.json").exists():
        return "no_candidate"
    result = invoke("score", iid, arm)
    return "scored" if result == 0 and (path / "endpoints.json").exists() else "score_error"


def execute(iid, arm):
    path = GEN / arm / iid
    if not (path / "started.json").exists():
        invoke("worker", iid, arm)
    f = path / "generation-status.json"
    return old.read(f)["status"] if f.exists() else "incomplete"


def go(p):
    with (CASH.parent / "queue.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        tasks = admit(p)
        report = {
            i: {a: dict(status="queued" if i in tasks else "not_admitted") for a in ARMS}
            for i in TASKS
        }

        def update(future, key, field):
            i, a = key
            report[i][a][field] = str(future.exception() or future.result())
            old.save(GEN / "queue.json", report)

        with (
            ThreadPoolExecutor(p["workers"]) as workers,
            ThreadPoolExecutor(p["graders"]) as graders,
        ):
            jobs = {workers.submit(execute, i, a): (i, a) for i in tasks for a in ARMS}
            scores = {}
            for fut in as_completed(jobs):
                i, a = jobs[fut]
                update(fut, (i, a), "status")
                if (GEN / a / i / "generation-status.json").exists():
                    scores[graders.submit(grade, i, a)] = (i, a)
            for fut in as_completed(scores):
                update(fut, scores[fut], "score")
        old.save(DEST / "queue.json", report)


def main():
    cmd, *args = sys.argv[1:]
    p = protocol()
    if cmd == "freeze":
        old.freeze_file(PLAN, p)
        return
    if p != old.read(PLAN):
        raise ValueError("Frozen protocol changed")
    if cmd == "go":
        return go(p)
    iid, arm = args
    if iid not in TASKS or arm.removesuffix("-delivery") not in ARMS:
        raise ValueError("Outside panel")

    def row_for(i):
        return next(r for r in p["rows"] if r["instance_id"] == i)

    if cmd == "worker" and arm in ARMS:
        old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            TEAM=p["team_tokens"],
            ARMS=ARMS,
            freeze=lambda: p,
            row_for=row_for,
            eligible_opening=old.bind(old.packet, DEST=DEST),
            opening_seed=opening,
            make_observer=observer,
        )(iid, arm, workflow_module=mod.workflow(arm), experience=False, dynamic_override=False)
    elif cmd == "score":
        old.bind(pilot.score, GEN=GEN, V=V, row_for=row_for, invoke=invoke)(iid, arm)
    elif cmd == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            score(iid, arm, V, V, frozen_panel=PLAN)
    else:
        raise ValueError(cmd)


if __name__ == "__main__":
    main()
