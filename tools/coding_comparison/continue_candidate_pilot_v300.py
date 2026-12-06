"""Resume only the fourth registered triple, leaving the original quota stop intact."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_candidate_pilot_v300 import ARMS, DEST, GEN, freeze, freeze_file, invoke, read, totals


def go():
    plan = freeze()
    task = plan["pilot"][-1]
    amendment = read(DEST / "final-triple-admission.json")
    with (GEN / "queue.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stop = read(GEN / "stop.json")
        if task != stop["task"] or amendment["task"] != task:
            raise ValueError("This continuation is tied to the original stopped task")
        block = GEN / "blocks" / (task + ".json")
        if not block.exists():
            account = totals()
            if account.get("pending", 0) or any(
                (GEN / arm / task / "started.json").exists() for arm in ARMS
            ):
                raise ValueError("The remaining triple already has in-flight work")
            paid = sum(account.values())
            available = amendment["cash_ceiling"] - paid
            if paid != amendment["settled_before"] or available < amendment["reserve_nano"]:
                raise ValueError("Admission exceeds available funds")
            freeze_file(
                block,
                dict(
                    task=task,
                    cap=paid + amendment["reserve_nano"],
                    reserved=amendment["reserve_nano"],
                ),
            )
        expected = dict(
            task=task,
            cap=amendment["settled_before"] + amendment["reserve_nano"],
            reserved=amendment["reserve_nano"],
        )
        if read(block) != expected or expected["cap"] > amendment["cash_ceiling"]:
            raise ValueError("Continuation block differs from approved amendment")
        with ThreadPoolExecutor(3) as workers, ThreadPoolExecutor(2) as scorers:
            grading = []
            jobs = {
                workers.submit(invoke, "worker", task, arm): arm
                for arm in ARMS
                if not (GEN / arm / task / "started.json").exists()
            }
            for fut in as_completed(jobs):
                arm = jobs[fut]
                fut.result()
                if (GEN / arm / task / "episode/candidate-lock.json").exists():
                    grading.append(scorers.submit(invoke, "score", task, arm))
            for arm in ARMS:
                if (
                    arm not in jobs.values()
                    and (GEN / arm / task / "episode/candidate-lock.json").exists()
                    and not (GEN / arm / task / "endpoints.json").exists()
                ):
                    grading.append(scorers.submit(invoke, "score", task, arm))
            for fut in grading:
                if fut.result():
                    raise RuntimeError("Score process did not close cleanly")
        ended = {arm: read(GEN / arm / task / "generation-status.json")["status"] for arm in ARMS}
        freeze_file(
            GEN / "final-triple-ended.json", dict(task=task, status=ended, account=totals())
        )


if __name__ == "__main__":
    go()
