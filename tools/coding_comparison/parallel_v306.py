"""Admit intact triples at a soft ¥10 each, keeping v306's request-level cash ceiling."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_complementarity_v306 as runner

DEST = runner.CHECKS.with_name(runner.FULL)
GEN = runner.prior.GEN.with_name(runner.FULL)
read = runner.old.read
RULE = DEST / "parallel-r1.json"


def pending_tasks(plan, gen):
    return [
        iid
        for iid in plan["pilot"]
        if not (gen / "blocks" / (iid + ".json")).exists()
        and not any((gen / arm / iid / "started.json").exists() for arm in plan["arms"])
    ]


def admit(plan, rule):
    arms = plan["arms"]
    if (
        rule["protocol_sha256"] != runner.old.digest(DEST / "protocol.json")
        or rule["cash_ceiling"] != plan["cash_ceiling"]
        or rule["ledger"] != plan["ledger"]
        or rule["reserve_per_task"] != 10_000_000_000
        or plan["source"] != runner.old.digest(Path(runner.role.__file__))
    ):
        raise ValueError("Unexpected runtime or budget")
    tasks = pending_tasks(plan, GEN)
    for iid in tasks:
        for arm, expected in [("gold", True), ("empty", False)]:
            result = read(GEN.parents[1] / "scores" / runner.FULL / arm / iid / "score.json")
            if result.get("resolved") is not expected:
                raise ValueError(f"Missing control for {iid}/{arm}")
    with sqlite3.connect(runner.CASH, timeout=30) as c:
        c.execute("BEGIN IMMEDIATE")
        used = c.execute(
            "SELECT coalesce(sum(amount),0) FROM calls WHERE status IN ('settled','pending')"
        ).fetchone()[0]
        active = sum(
            any(not (GEN / a / iid / "generation-status.json").exists() for a in arms)
            for iid in plan["pilot"]
            if iid not in tasks
        )
        allowed = max(0, (plan["cash_ceiling"] - used) // rule["reserve_per_task"] - active)
        admitted = []
        for iid in tasks[:allowed]:
            block = GEN / "blocks" / (iid + ".json")
            block.parent.mkdir(exist_ok=True)
            tmp = block.with_suffix(".parallel.tmp")
            data = dict(
                task=iid,
                arms=arms,
                reserved=rule["reserve_per_task"],
                cap=plan["cash_ceiling"],
                admission="parallel-r1",
                used_at_admission=used,
            )
            tmp.write_text(json.dumps(data, indent=2) + "\n")
            try:
                os.link(tmp, block)
                admitted.append(iid)
            except FileExistsError:
                pass  # the prior coordinator admitted this task
            finally:
                tmp.unlink()
    return admitted


def execute(iid, arm):
    path = GEN / arm / iid
    if (path / "started.json").exists():
        return "existing"
    # Each worker also holds the original exclusive attempt lock before writing its identity.
    return runner.dispatch(GEN, "full", "worker", iid, arm)


def score(iid, arm):
    path = GEN / arm / iid
    if (path / "endpoints.json").exists():
        return "existing"
    if (
        not (path / "generation-status.json").exists()
        or not (path / "episode/candidate-lock.json").exists()
    ):
        return "no_locked_result"
    return runner.dispatch(GEN, "full", "score", iid, arm)


def main():
    plan = read(DEST / "protocol.json")
    rule = read(RULE)
    if (
        not (runner.CHECKS / "window-results.json").exists()
        or not (runner.CHECKS / "full-sdk.json").exists()
    ):
        raise ValueError("Earlier stages are incomplete")
    with (GEN / "parallel.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        admitted = admit(plan, rule)
        state = dict(admitted=admitted, started=time.time(), generation={}, scoring={})

        def record():
            runner.old.save(GEN / "parallel-status.json", state)

        record()
        with (
            ThreadPoolExecutor(rule["workers"]) as workers,
            ThreadPoolExecutor(rule["scorers"]) as graders,
        ):
            jobs = {workers.submit(execute, i, a): (i, a) for i in admitted for a in plan["arms"]}
            # Existing coordinator skips started arms. Let it finish scoring before taking
            # ownership of any remaining endpoints, without blocking the new generators.
            with (runner.CASH.parent / "queue.lock").open("a") as ownership:
                fcntl.flock(ownership, fcntl.LOCK_EX)
                scores = {}
                for future in as_completed(jobs):
                    i, a = jobs[future]
                    state["generation"][i + "/" + a] = str(future.exception() or future.result())
                    scores[graders.submit(score, i, a)] = (i, a)
                    record()
                for future in as_completed(scores):
                    i, a = scores[future]
                    state["scoring"][i + "/" + a] = str(future.exception() or future.result())
                    record()
                state["finished"] = time.time()
                record()


if __name__ == "__main__":
    main()
