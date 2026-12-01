"""Fund complete K/Current/Coverage blocks sharing a prospective checkpoint."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_osa_coverage_pair as paired
from verified25_provider import ROOT, RUN, LIMIT

V254 = sys.argv[1:2] == ["--v254"]
NEXT = V254 or sys.argv[1:2] == ["--v252"]
if NEXT:
    del sys.argv[1]
VERSION = "osa-evidence-v254" if V254 else "osa-contract-v252" if NEXT else "osa-yield-v250"
PLAN = json.loads((ROOT / "artifacts" / VERSION / "protocol.json").read_bytes())
OUT = RUN / "generation" / VERSION
ROWS = {r["instance_id"]: r for r in PLAN["rows"]}
ARMS = PLAN["conditions"]


def read(p):
    return json.loads(p.read_bytes())


def child(row, arm):
    if NEXT:
        from proworksim import software_osa_contract_v251 as policy
    else:
        from proworksim import software_osa_yield_v250 as policy
    from proworksim.software_osa_delivery_ready import DeliveryReadyExecution

    if NEXT:
        digests = {
            name: sha256((ROOT / name).read_bytes()).hexdigest() for name in PLAN["source_sha256"]
        }
        if digests != PLAN["source_sha256"]:
            raise ValueError("Frozen protocol source changed before dispatch")
        dest = OUT / arm / row["instance_id"] / "source-attestation.json"
        dest.write_text(json.dumps(digests, indent=2) + "\n")
    cp = OUT / "checkpoints" / row["instance_id"] / "checkpoint"
    common = arm == "prefix"
    remaining = (
        PLAN["prefix_limit"] if common else LIMIT - read(cp / "manifest.json")["prefix_tokens"]
    )
    condition = arm
    if V254 and arm in {"prefix", "v3"}:
        from proworksim import software_osa_evidence_v253 as policy
    if V254 and arm in {"v2", "v3"}:
        condition = "coverage"
    observer = (policy.PrefixObserver if V254 and common else policy.Observer)(cp, condition, 5)
    exp = SimpleNamespace(
        common=common,
        initial=row["initial"],
        arm="K" if arm == "fixed" else "O-DYNAMIC",
        policy=policy if condition == "coverage" else policy.old.current,
        meter=paired.Meter(row, arm, remaining, version=VERSION, cap=PLAN["cap_nanoyuan"]),
        prefix_limit=PLAN["prefix_limit"],
        observer=observer,
    )
    paired.generate(
        row, version=VERSION, method=arm, execution=DeliveryReadyExecution, experiment=exp
    )


def invoke(iid, arm):
    dest = OUT / arm / iid
    dest.mkdir(parents=True, exist_ok=False)
    with (dest / "launch.log").open("wb") as log:
        subprocess.run(
            [
                *paired.LOADER,
                __file__,
                *(["--v254" if V254 else "--v252"] if NEXT else []),
                iid,
                arm,
            ],
            stdout=log,
            stderr=log,
            check=True,
        )
    return read(dest / "episode/result.json")["status"]


def grade(iid, method):
    receipt = RUN / "scores" / VERSION / method / iid / "score.json"
    if not receipt.exists():
        subprocess.run(
            [*paired.LOADER, HERE / "score_verified25.py", iid, method, VERSION], check=True
        )
    return read(receipt)["resolved"]


def controls(iid):
    positive = grade(iid, "gold")
    negative = grade(iid, "empty")
    return positive is True and negative is False


def run_block(iid):
    path = OUT / "blocks" / (iid + ".json")
    if path.exists():
        return
    status = {"task": iid, "branches": {}}
    if not paired.admit_block(iid, arms=len(ARMS), version=VERSION, cap=PLAN["cap_nanoyuan"]):
        print("Full block not affordable", iid, flush=True)
        return
    try:
        status["prefix"] = invoke(iid, "prefix")
        if status["prefix"] == "qualified":
            identity = read(OUT / "checkpoints" / iid / "checkpoint/manifest.json")["identity"]
            with ThreadPoolExecutor(3) as workers:
                futures = {workers.submit(invoke, iid, a): a for a in ARMS}
                for future in as_completed(futures):
                    arm = futures[future]
                    try:
                        status["branches"][arm] = future.result()
                        if status["branches"][arm] == "closed":
                            proof = read(OUT / arm / iid / "episode/fork.json")["proof"]
                            if proof["checkpoint_identity"] != identity:
                                raise ValueError("Inconsistent checkpoint")
                            status[arm] = {m: grade(iid, m) for m in (arm, arm + "-delivery")}
                    except Exception as error:
                        status["branches"][arm] = repr(error)
    except Exception as error:
        status["error"] = repr(error)
    finally:
        with paired.db() as db:
            db.execute(
                "update calls set status='released',amount=0 where id=? and status='block_hold'",
                (paired.hold(iid, VERSION),),
            )
        path.write_text(json.dumps(status, indent=2) + "\n")
        print(iid, status, flush=True)


def main():
    if len(sys.argv) == 3:
        iid, arm = sys.argv[1:]
        if arm not in ["prefix", *ARMS]:
            raise ValueError(arm)
        child(ROWS[iid], arm)
        return
    (OUT / "blocks").mkdir(parents=True, exist_ok=True)
    tmp = OUT / "tmp"
    tmp.mkdir(exist_ok=True)
    os.environ["TMPDIR"] = str(tmp)
    with (OUT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with ThreadPoolExecutor(2) as pool:
            checks = {iid: pool.submit(controls, iid) for iid in ROWS}
            for iid, future in checks.items():
                try:
                    if future.result():
                        run_block(iid)
                    else:
                        print(iid, "Control mismatch; excluded before generation", flush=True)
                except Exception as err:
                    print(iid, repr(err), flush=True)


if __name__ == "__main__":
    main()
