"""Full O2 retest of the nine original panel failures outside the three gap-study tasks."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fcntl
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_osa_gap3_v267 as base
from proworksim.software_fixed_organization_clone_v131 import clone_function, clone_namespace

ROOT = base.ROOT
VERSION, ARM = "osa-remaining9-v271", "O2-v270.1"
ART, GEN = ROOT / "artifacts" / VERSION, base.RUN / "generation" / VERSION
PROTOCOL = ART / "protocol.json"
LAST = ROOT / "artifacts/osa-seaborn-v270"


def freeze():
    panel = base.read(base.SOURCE)
    results = base.SOURCE.with_name("results.json")
    studied = ROOT / "artifacts/osa-gap3-v267/results.json"
    previous = base.read(LAST / "protocol.json")
    old_account = base.read(LAST / "results.json")
    failed = [
        r["task"] for r in base.read(results)["rows"] if r["endpoints"]["code"]["resolved"] is False
    ]
    used = {r["task"] for r in base.read(studied)["rows"]}
    rows = [r for r in panel["rows"] if r["instance_id"] in failed and r["instance_id"] not in used]
    if len(failed) != 12 or len(used) != 3 or len(rows) != 9 or GEN.exists() or PROTOCOL.exists():
        raise ValueError("Panel membership, prior attempts or output identity changed")
    for row in rows:
        config = base.read(base.original.checked(row["configuration"]))
        if (
            config["public_task"]["instance_id"],
            config["public_task"]["base_commit"],
            config["scorer_request_base"]["image"]["image_id"],
        ) != (row["instance_id"], row["base_commit"], row["image_name"]):
            raise ValueError("Frozen repository or image mismatch")
    with sqlite3.connect(f"file:{ROOT / previous['ledger']}?mode=ro", uri=True) as db:
        paid = db.execute(
            "SELECT COALESCE(SUM(amount),0) FROM calls WHERE status='settled'"
        ).fetchone()[0]
        if db.execute(
            "SELECT 1 FROM calls WHERE status='pending' OR arm=? LIMIT 1", (ARM,)
        ).fetchone():
            raise ValueError("Existing reservations or reused batch identity")
    if paid != old_account["spent_account_nanoyuan"]:
        raise ValueError("The opening charge differs from the closed account")
    available = 110_000_000_000
    code = (
        set(previous["code"])
        | set(panel["code"])
        | {str(Path(__file__).resolve().relative_to(ROOT))}
    )
    sources = [base.SOURCE, results, studied, LAST / "results.json", LAST / "stall-followup.json"]
    plan = {
        "version": VERSION,
        "arm": ARM,
        "created": time.time(),
        "solver_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "selection": "All original v265 official code failures except the three tasks independently retested in v267–v270, retaining original panel order",
        "previously_retested": sorted(used),
        "rows": rows,
        "condition": "One fresh repository start per task with the released v270.1 dynamic O2 controller. Only the original issue, initial repository and public task materials enter generation.",
        "model": panel["model"],
        "thinking": panel["thinking"],
        "team_tokens": panel["team_tokens"],
        "team_start": panel["team_start"],
        "context": panel["context"],
        "provider_seed_sent": panel["provider_seed_sent"],
        "endpoints": previous["endpoints"],
        "account": "v266 continued",
        "ledger": previous["ledger"],
        "previous_cash_cap_nanoyuan": old_account["cash_cap_nanoyuan"],
        "opening_spent_nanoyuan": paid,
        "cash_cap_nanoyuan": paid + available,
        "available_at_start_nanoyuan": available,
        "concurrent_episodes": len(rows),
        "simultaneous_environment_starts": 4,
        "concurrent_graders": 2,
        "sources": {str(p.relative_to(ROOT)): base.digest(p) for p in sources},
        "code": {name: base.digest(ROOT / name) for name in sorted(code)},
    }
    (GEN / "scratch").mkdir(parents=True)
    base.save(PROTOCOL, plan)


def queue(plan, invoke):
    pending = [r["instance_id"] for r in plan["rows"]]
    tasks = list(pending)
    running, scoring, exceptions = {}, {}, {}
    resources = clone_function(base.original.resources, {**vars(base.original), "GEN": GEN})
    start, peaks = time.time(), {"generation": 0, "scoring": 0}
    with (
        (GEN / "queue.lock").open("a") as lock,
        ThreadPoolExecutor(plan["concurrent_episodes"]) as workers,
        ThreadPoolExecutor(plan["concurrent_graders"]) as graders,
        sqlite3.connect(f"file:{ROOT / plan['ledger']}?mode=ro", uri=True) as db,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (ART / "queue-closed.json").is_file():
            return
        sample = base.original.cpu_sample()
        while pending or running or scoring:
            sample, host = resources(sample)
            admitted = {
                t for (t,) in db.execute("SELECT DISTINCT task FROM calls WHERE arm=?", (ARM,))
            }
            starting = sum(iid not in admitted for iid in running.values())
            while (
                pending
                and len(running) < plan["concurrent_episodes"]
                and starting < plan["simultaneous_environment_starts"]
                and host["can_start"]
            ):
                iid = pending.pop(0)
                f = workers.submit(invoke, ["worker", iid], GEN / ARM / iid / "generation.log")
                running[f] = iid
                starting += int(iid not in admitted)
            peaks["generation"] = max(peaks["generation"], len(running))
            peaks["scoring"] = max(peaks["scoring"], min(len(scoring), plan["concurrent_graders"]))
            base.save(
                GEN / "progress.json",
                dict(
                    queued=pending,
                    generating=list(running.values()),
                    grading=list(scoring.values()),
                    host=host,
                    exceptions=exceptions,
                    time=time.time(),
                ),
            )
            if not running and not scoring:
                time.sleep(2)
                continue
            done, _ = wait([*running, *scoring], timeout=2, return_when=FIRST_COMPLETED)
            for f in done:
                generating = f in running
                iid = (running if generating else scoring).pop(f)
                stage = "generation" if generating else "scoring"
                folder = GEN / ARM / iid
                try:
                    rc = f.result()
                    if generating:
                        status = base.read(folder / "generation-status.json")
                        if status["status"] == "closed":
                            job = graders.submit(invoke, ["grade", iid], folder / "grading.log")
                            scoring[job] = iid
                            continue
                        raise RuntimeError(status.get("error") or status["status"])
                    ends = base.read(folder / "endpoints.json")
                    if rc or any(
                        type(ends[k].get("resolved")) is not bool for k in ("code", "delivery")
                    ):
                        raise RuntimeError("No determinate score for both locked endpoints")
                except (OSError, KeyError, ValueError, RuntimeError) as exc:
                    exceptions[iid] = dict(stage=stage, detail=str(exc))
        base.save(
            ART / "queue-closed.json",
            dict(
                started=start, finished=time.time(), tasks=tasks, peaks=peaks, exceptions=exceptions
            ),
        )
        base.save(
            GEN / "progress.json",
            dict(queued=[], generating=[], grading=[], exceptions=exceptions, time=time.time()),
        )


def main(action, *args):
    if action == "freeze":
        freeze()
        return
    plan = base.read(PROTOCOL)
    ids = tuple(r["instance_id"] for r in plan["rows"])
    batch = clone_namespace(
        base,
        __file__=__file__,
        VERSION=VERSION,
        ARM=ARM,
        ART=ART,
        GEN=GEN,
        PROTOCOL=PROTOCOL,
        IDS=ids,
    )
    if action == "run":
        if any(base.digest(ROOT / p) != h for p, h in plan["code"].items()):
            raise ValueError("Frozen execution code changed")
        queue(plan, batch["invoke"])
        batch["summarize"](plan)
    elif action == "summarize":
        batch["summarize"](plan)
    elif action in {"worker", "grade", "official"}:
        row = next(r for r in plan["rows"] if r["instance_id"] == args[0])
        if action == "worker":
            batch["worker"](plan, row)
        elif action == "grade":
            batch["grade"](row)
        else:
            from score_verified25 import score

            iid, label, revision = args
            if label not in (ARM, ARM + "-delivery") or revision not in (
                VERSION,
                VERSION + "-locked-retry",
            ):
                raise ValueError("Unregistered scoring identity")
            score(
                iid,
                label,
                revision,
                generation=VERSION,
                frozen_panel=PROTOCOL,
                bounded_pylint_retry=iid == "pylint-dev__pylint-4970" and revision != VERSION,
            )
    else:
        raise ValueError("Unknown batch command")


if __name__ == "__main__":
    main(*sys.argv[1:])
