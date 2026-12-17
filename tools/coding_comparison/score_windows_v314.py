"""Post hoc Verified grading of locked v314 A-D trees only. No generation access."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_windows_v314 as trial
from run_windows_v314 import old, GEN, DEST, ARMS, TASKS, V, PLAN, ROWS

invoke = old.bind(trial.prev.batch.invoke, __file__=__file__, GEN=GEN)
grade = old.bind(trial.prev.batch.grade, invoke=invoke, GEN=GEN)


def run():
    if sys.argv[1:] == ["all"]:
        with (GEN / "scoring.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            evidence = old.read(DEST / "audit.json")
            if set(evidence["paired_complete_tasks"]) != set(TASKS):
                raise RuntimeError("Incomplete four-way comparison")
            with ThreadPoolExecutor(10) as pool:
                jobs = {pool.submit(grade, t, a): (t, a) for t in TASKS for a in ARMS}
                for future in as_completed(jobs):
                    print(*jobs[future], future.exception() or future.result(), flush=True)
        return
    entry, task, method = sys.argv[1:]
    arm = method.removesuffix("-delivery")
    if task not in ROWS or arm not in list(ARMS) or ROWS[task]["benchmark"] != "Verified":
        raise ValueError("Outside the 48 frozen windows")
    folder = GEN / arm / task
    if old.read(folder / "generation-status.json")["status"] != "closed":
        raise RuntimeError("Missing final state")
    if entry == "score" and arm == method:
        from run_experience_panel_v275 import score_branch

        def read(path):
            data = old.read(path)
            if path == folder / "generation-status.json":
                if data["instance_id"] != task or data["condition"] != arm:
                    raise ValueError("Branch identity mismatch")
                return dict(data, episode=str((folder / "episode").relative_to(trial.ROOT)))
            return data

        def official(iid, label):
            result = invoke("official", iid, label)
            path = GEN.parents[1] / "scores" / V / label / iid / "score.json"
            record = (
                old.read(path)
                if path.exists()
                else dict(resolved=None, reason=f"scorer exit {result}")
            )
            return dict(**record, receipt=str(path.relative_to(trial.ROOT)))

        status = old.read(folder / "generation-status.json")
        if status.get("framework") == "OpenHands-Single":
            from native_single import grade as native_grade

            if status["instance_id"] != task or status["condition"] != arm:
                raise ValueError("Foreign native candidate")
            if not (folder / "endpoints.json").exists():
                native_grade(folder, status, official)
            return
        return old.bind(score_branch, GEN=GEN, read=read, grade=official)(task, arm)
    if entry != "official":
        raise ValueError(entry)
    from score_verified25 import score

    if not (GEN.parents[1] / "scores" / V / method / task / "score.json").exists():
        score(task, method, V, V, frozen_panel=PLAN)


if __name__ == "__main__":
    run()
