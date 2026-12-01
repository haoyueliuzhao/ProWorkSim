"""Fund a whole matched pair before collecting its common prospective checkpoint."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_verified25_osa import ROOT, RUN, PLAN, generate, SharedMeter, LIMIT

SPEC = ROOT / "artifacts/osa-coverage-v1/protocol.json"
VERSION = "osa-coverage-v1"
OUT = RUN / "generation" / VERSION
CAP = json.loads(
    (ROOT / "artifacts/coding-baselines-25-20261130/closeout25-authority.json").read_bytes()
)["cap_nanoyuan"]
LOADER = [ROOT / ".venv/bin/python", ROOT / "tools/run_offline_scorer_v096.py"]


def db():
    return sqlite3.connect(RUN / "cash.sqlite", timeout=60)


def hold(iid, version=VERSION):
    return version + "/hold/" + iid


def admit_block(iid, *, arms=2, version=VERSION, cap=None):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("select 1 from calls where id=?", (hold(iid, version),)).fetchone():
            raise ValueError("Attempt identity already consumed")
        amount = arms * LIMIT * 8000
        if conn.execute("select coalesce(sum(amount),0) from calls").fetchone()[0] + amount > (CAP if cap is None else cap):
            return False
        conn.execute(
            "insert into calls values(?,?,?,'block_hold',0,?,NULL)",
            (hold(iid, version), version + "/hold", iid, amount),
        )
    return True


class Meter(SharedMeter):
    def __init__(self, row, arm, limit, *, version=VERSION, cap=CAP):
        super().__init__(
            row["instance_id"], row["index"], version=version, method=arm, cap_nanoyuan=cap
        )
        self.hold_id = hold(self.iid, version)
        self.limit = limit

    def admit(self, slot, limit):
        if slot != self.slot or limit != self.limit:
            raise ValueError("Mismatched branch ceiling")

    def reserve(self, slot, rid, upper):
        self.admit(slot, self.limit)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            used = conn.execute(
                "select coalesce(sum(tokens),0) from calls where method=? and task=?",
                (self.label, self.iid),
            ).fetchone()[0]
            if used + upper > self.limit:
                raise RuntimeError("Task token limit")
            if (
                conn.execute(
                    "update calls set amount=amount-? where id=? and status='block_hold' and amount>=?",
                    (upper * 8000, self.hold_id, upper * 8000),
                ).rowcount
                != 1
            ):
                raise RuntimeError("Block hold exhausted")
            conn.execute(
                "insert into calls values(?,?,?,'pending',?,?,NULL)",
                (rid, self.label, self.iid, upper, upper * 8000),
            )

    def settle(self, rid, body):
        from proworksim.software_benchmark_deepseek_contract_v105 import normalize_usage

        u = normalize_usage(body)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            reserved = conn.execute(
                "select amount,tokens from calls where id=? and status='pending'", (rid,)
            ).fetchone()
            if not reserved or u["total_tokens"] > reserved[1]:
                raise ValueError("Reservation mismatch")
            conn.execute(
                "update calls set status='settled', amount=?,tokens=?,usage=? where id=?",
                (u["peak_cost_nanoyuan"], u["total_tokens"], json.dumps(body["usage"]), rid),
            )
            conn.execute(
                "update calls set amount=amount+? where id=?",
                (reserved[0] - u["total_tokens"] * 8000, self.hold_id),
            )
        return u

    def http_error(self, rid):
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "select amount from calls where id=? and status='pending'", (rid,)
            ).fetchone()
            if not row:
                raise ValueError("Missing request")
            conn.execute("update calls set amount=amount+? where id=?", (row[0], self.hold_id))
            conn.execute(
                "update calls set status='http_error',amount=0,tokens=0 where id=?", (rid,)
            )


def child(row, arm, spec):
    from proworksim import software_osa_coverage as coverage
    from proworksim.software_osa_delivery_ready import DeliveryReadyExecution

    cp = OUT / "checkpoints" / row["instance_id"] / "checkpoint"
    common = arm == "prefix"
    remaining = (
        spec["prefix_limit"]
        if common
        else LIMIT - json.loads((cp / "manifest.json").read_bytes())["prefix_tokens"]
    )
    observer = coverage.PairObserver(cp, arm, spec["stall_gap"])
    experiment = SimpleNamespace(
        common=common,
        observer=observer,
        policy=coverage if arm == "coverage" else coverage.current,
        meter=Meter(row, arm, remaining),
        prefix_limit=spec["prefix_limit"],
    )
    generate(
        row, version=VERSION, method=arm, execution=DeliveryReadyExecution, experiment=experiment
    )


def invoke(iid, arm):
    dst = OUT / arm / iid
    dst.mkdir(parents=True, exist_ok=False)
    with (dst / "launch.log").open("wb") as log:
        subprocess.run([*LOADER, __file__, iid, arm], stdout=log, stderr=log, check=True)
    return json.loads((dst / "episode/result.json").read_bytes())


def grade(iid, arm):
    for method in (arm, arm + "-delivery"):
        subprocess.run([*LOADER, HERE / "score_verified25.py", iid, method, VERSION], check=True)


def main():
    spec = json.loads(SPEC.read_bytes())
    tasks = {r["instance_id"]: r for r in json.loads(PLAN.read_bytes())["rows"]}
    if len(sys.argv) == 3:
        iid, arm = sys.argv[1:]
        if iid not in spec["order"] or arm not in {"prefix", "current", "coverage"}:
            raise ValueError("Outside protocol")
        child(tasks[iid], arm, spec)
        return
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / "tmp"
    tmp.mkdir(exist_ok=True)
    os.environ["TMPDIR"] = str(tmp)
    with (OUT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for iid in spec["order"]:
            if not admit_block(iid):
                print("Whole pair not affordable:", iid, flush=True)
                break
            try:
                prefix = invoke(iid, "prefix")
                if prefix["status"] == "no_eligible_state":
                    continue
                if prefix["status"] != "qualified":
                    raise RuntimeError(prefix.get("error", prefix["status"]))
                with ThreadPoolExecutor(2) as pool:
                    futures = [pool.submit(invoke, iid, a) for a in ("current", "coverage")]
                    results = [f.result() for f in futures]
                    grades = [
                        pool.submit(grade, iid, a)
                        for a, r in zip(("current", "coverage"), results)
                        if r["status"] == "closed"
                    ]
                    for f in grades:
                        f.result()
                if any(r["status"] != "closed" for r in results):
                    raise RuntimeError("Incomplete pair; diagnose before another block")
            finally:
                with db() as conn:
                    conn.execute(
                        "update calls set status='released',amount=0 where id=? and status='block_hold'",
                        (hold(iid),),
                    )


if __name__ == "__main__":
    main()
