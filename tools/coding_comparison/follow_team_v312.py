"""Serialize v311 and v312 on the shared account. Never restart an attempted branch."""

import fcntl
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "runs/coding-baselines-25-20261130/generation"
DEST = ROOT / "artifacts"
HERE = Path(__file__).resolve().parent


def load(f):
    return json.loads(f.read_bytes())


def dispatch(script, *args):
    cmd = ["/usr/bin/python3", "tools/run_offline_scorer_v096.py", str(HERE / script), *args]
    return subprocess.run(cmd, cwd=ROOT, check=False).returncode


def follow():
    pilot = DEST / "osa-team-v311"
    stage = DEST / "osa-team-v312"
    plan = load(stage / "protocol.json")
    cash = ROOT / plan["ledger"]
    if plan["cash_binding"] != load(pilot / "protocol.json")["cash_binding"]:
        raise ValueError("Mismatched ledger amendment")

    def paused():
        return any((GEN / d.name / "PAUSE").exists() for d in (pilot, stage))

    with (cash.parent / "queue.lock").open("r") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        if paused() or not (pilot / "queue.json").is_file():
            raise RuntimeError("Pilot paused or interrupted")
        first = load(pilot / "queue.json")
        if any(x["status"] == "queued" for t in first.values() for x in t.values()):
            raise ValueError("Pilot has outstanding work")
    # A reporting error is isolated from the following experiment.
    print("pilot audit exit", dispatch("audit_team_v311.py", "311", "final"), flush=True)
    root = GEN / stage.name
    while not paused():
        fresh = [t for t in plan["pilot"] if not (root / "blocks" / (t + ".json")).is_file()]
        if not fresh:
            break
        with sqlite3.connect(cash.as_uri() + "?mode=ro", uri=True) as db:
            used, held = db.execute(
                "select sum(case when status='settled' then amount else 0 end),sum(case when status='pending' then amount else 0 end) from calls"
            ).fetchone()
        if held or used + plan["reserve"] > plan["cash_ceiling"]:
            print("insufficient room for an intact pair or outstanding reservation", flush=True)
            break
        if dispatch("run_team_v311.py", "go", "312"):
            raise RuntimeError("Stage queue interrupted; keep identities intact")
        if not any((root / "blocks" / (t + ".json")).is_file() for t in fresh):
            break
    if not paused() and (stage / "queue.json").exists():
        print("evolution audit exit", dispatch("audit_team_v311.py", "312", "final"), flush=True)


if __name__ == "__main__":
    follow()
