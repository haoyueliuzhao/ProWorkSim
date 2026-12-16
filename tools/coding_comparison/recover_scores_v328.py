"""Re-enter only grading that failed at Python startup, preserving both receipts."""

import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from run_local_v328 import ROOT, WORK, GEN, ROWS, ARMS, read, digest

CODE = Path(__file__).parent.resolve()
SCORER = ROOT / "tools/run_offline_scorer_v096.py"
ERROR = "ModuleNotFoundError: No module named 'encodings'"


def clean():
    return {
        k: v
        for k, v in os.environ.items()
        if k not in {"PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "VIRTUAL_ENV"}
    }


def checked(base, arm, task):
    assert arm in ARMS and task in ROWS
    inp = read(base / "grade-inputs.json")
    assert digest(base / "episode/closure/lock.json") == inp["episode_lock"]["sha256"]
    record = read(base / "endpoints.json")
    for kind in ["code", "delivery"]:
        info = record[kind]
        assert all(info[k] == v for k, v in inp["endpoints"][kind].items())
        if info["resolved"] is not None:
            continue
        label = arm + ("-delivery" if kind == "delivery" else "")
        log = GEN / "logs" / f"official-{label}-{task}.log"
        pred = read(GEN / label / task / "prediction.json")
        assert pred["instance_id"] == task and pred["model_name_or_path"] == label
        assert hashlib.sha256(pred["model_patch"].encode()).hexdigest() == info["patch"]
        assert info["reason"] == "scorer exit 1" and ERROR in log.read_text()
        assert (
            ROOT / info["receipt"]
            == GEN.parents[1] / "scores" / "osa-local-v328" / label / task / "score.json"
        )
    return record


def recover(task, arm):
    base = GEN / arm / task
    record = checked(base, arm, task)
    if all(v["resolved"] is not None for v in record.values()):
        return
    archive = base / "endpoints-before-python-recovery.json"
    if not archive.exists():
        archive.write_bytes((base / "endpoints.json").read_bytes())
    out = copy.deepcopy(record)
    for key in ("code", "delivery"):
        v = out[key]
        if v["resolved"] is not None:
            continue
        if key == "delivery" and all(v[k] == out["code"][k] for k in ["patch", "tree"]):
            v.update(
                resolved=out["code"]["resolved"],
                reason=None,
                status="identical_locked_code",
                receipt=out["code"]["receipt"],
            )
            continue
        label = arm + ("-delivery" if key == "delivery" else "")
        receipt = ROOT / v["receipt"]
        if not receipt.is_file():
            assert not receipt.parent.exists(), "An evaluation may already be active"
            with (GEN / "logs" / f"clean-score-{label}-{task}.log").open("xb") as log:
                subprocess.run(
                    [
                        "/usr/bin/python3",
                        str(SCORER),
                        str(CODE / "run_local_v328.py"),
                        "official",
                        task,
                        label,
                    ],
                    env=clean(),
                    cwd=ROOT,
                    stdout=log,
                    stderr=log,
                    check=True,
                )
        score = read(receipt)
        assert type(score["resolved"]) is bool, score
        v.update(**score, status="official_report")
    tmp = base / "clean.endpoints.tmp"
    tmp.write_text(json.dumps(out, indent=2) + "\n")
    tmp.replace(base / "endpoints.json")
    print(task, arm, out["code"]["resolved"], out["delivery"]["resolved"], flush=True)


def main():
    with (WORK / "score-recovery.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        seen = set()
        while True:
            finished = read(GEN / "summary.json")
            for task in ROWS:
                for arm in ARMS:
                    if (task, arm) in seen or not read(GEN / arm / task / "endpoints.json"):
                        continue
                    seen.add((task, arm))
                    try:
                        recover(task, arm)
                    except Exception as exc:
                        print(task, arm, repr(exc), flush=True)
            if "--once" in sys.argv:
                return
            if finished:
                # Keep an audit copy of the pre-reconciliation totals.
                prev = GEN / "summary-before-python-recovery.json"
                if not prev.exists():
                    prev.write_bytes((GEN / "summary.json").read_bytes())
                for cmd in [
                    ["report_local_v318.py", "save", "v328"],
                    ["observe_local_v328.py", "--final"],
                ]:
                    subprocess.run(
                        ["/usr/bin/python3", str(CODE / cmd[0]), *cmd[1:]],
                        env=clean(),
                        cwd=ROOT,
                        check=True,
                    )
                return
            time.sleep(8)


if __name__ == "__main__":
    main()
