"""Six frozen, matched fresh tasks. Physical requests debit the original capped ledger."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_verified25_osa import ROOT, RUN, PLAN, generate

SPEC = ROOT / "artifacts/coding-baselines-25-20261130/work-view-pairs.json"
VERSION = "work-view-pilot-v1"
ARMS = ("graph-reference", "current-work-view")
LOADER = [ROOT / ".venv/bin/python", ROOT / "tools/run_offline_scorer_v096.py"]


def run_one(iid, arm):
    dst = RUN / "generation" / VERSION / arm / iid
    dst.mkdir(exist_ok=True, parents=True)
    if not (dst / "episode").exists():
        with (dst / "launcher.log").open("ab") as log:
            subprocess.run([*LOADER, __file__, iid, arm], stdout=log, stderr=log, check=True)
    return iid, arm


def grade(iid, arm):
    for name in (arm, arm + "-delivery"):
        pred = RUN / "generation" / VERSION / name / iid / "prediction.json"
        if pred.exists() and not (RUN / "scores" / VERSION / name / iid).exists():
            subprocess.run([*LOADER, HERE / "score_verified25.py", iid, name, VERSION], check=True)


if __name__ == "__main__":
    spec = json.loads(SPEC.read_bytes())
    if len(sys.argv) == 3:
        iid, arm = sys.argv[1:]
        if iid not in spec["tasks"] or arm not in ARMS:
            raise ValueError("Outside frozen pilot")
        from proworksim.software_organization_graph_reference_execution import (
            GraphReferenceExecution,
        )
        from proworksim.software_worker_work_view import WorkViewExecution

        row = next(r for r in json.loads(PLAN.read_bytes())["rows"] if r["instance_id"] == iid)
        generate(
            row,
            version=VERSION,
            method=arm,
            execution=GraphReferenceExecution if arm == ARMS[0] else WorkViewExecution,
        )
    else:
        root = RUN / "generation" / VERSION
        root.mkdir(exist_ok=True, parents=True)
        with (
            (root / "coordinator.lock").open("a") as lock,
            ThreadPoolExecutor(6) as workers,
            ThreadPoolExecutor(2) as graders,
        ):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            futures = [
                workers.submit(run_one, iid, arm)
                for i, iid in enumerate(spec["tasks"])
                for arm in (ARMS if i % 2 == 0 else ARMS[::-1])
            ]
            scores = []
            for future in as_completed(futures):
                try:
                    scores.append(graders.submit(grade, *future.result()))
                except Exception as exc:
                    print(repr(exc), flush=True)
            for future in as_completed(scores):
                try:
                    future.result()
                except Exception as exc:
                    print(repr(exc), flush=True)
