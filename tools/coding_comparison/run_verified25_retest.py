"""Fresh matched episodes, followed by independent official scoring."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import subprocess
from run_verified25 import CACHE, PANEL, ROOT, RUN, episode

HERE = Path(__file__).resolve().parent
REV = "r3"


def generate(iid, method):
    dst = RUN / "generation" / REV / method / iid
    if not dst.exists():
        if method == "Agentless":
            loc = RUN / "Agentless-v2" / iid / "loc/loc_outputs.jsonl"
            if not loc.exists():
                subprocess.run(
                    [
                        CACHE / "venvs/agentless/bin/python",
                        HERE / "verified25_agentless_localize.py",
                        iid,
                    ],
                    env=localization_env(),
                    check=True,
                )
        episode(iid, method, REV)
    return dst / "prediction.json"


def localization_env():
    import os

    return dict(
        os.environ,
        PROJECT_FILE_LOC=str(RUN / "structures-v2"),
        PWS_AGENTLESS_PUBLIC_DATASET=str(CACHE / "public/SWE-bench_Verified"),
        HF_HOME=str(CACHE / "state/hf"),
        HF_HUB_OFFLINE="1",
        HF_DATASETS_OFFLINE="1",
    )


def score(pred):
    if not pred.is_file():
        return
    iid, method = pred.parent.name, pred.parent.parent.name
    out = RUN / "scores" / REV / method / iid
    if not out.exists():
        subprocess.run(
            [
                ROOT / ".venv/bin/python",
                ROOT / "tools/run_offline_scorer_v096.py",
                HERE / "score_verified25.py",
                iid,
                method,
                REV,
            ],
            check=True,
        )


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as workers, ThreadPoolExecutor(2) as graders:
        jobs = {
            workers.submit(generate, row["instance_id"], m): (row["instance_id"], m)
            for row in PANEL["rows"]
            for m in ("OpenHands-Single", "Agentless", "MAGIS")
        }
        grades = []
        for job in as_completed(jobs):
            try:
                grades.append(graders.submit(score, job.result()))
            except Exception as exc:
                print(jobs[job], repr(exc), flush=True)
        for grade in as_completed(grades):
            try:
                grade.result()
            except Exception as exc:
                print("scoring", repr(exc), flush=True)
