"""Admit complete S/K/F blocks after the verification-duty queue settles."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_verification_v303 as experiment
from proworksim import software_finish_v302 as shared
from proworksim import software_single_v303 as single

old, pilot = experiment.old, experiment.pilot
V = "osa-team-value-v303"
GEN = old.GEN.with_name(V)
DEST = old.DEST.with_name(V)
PLAN = DEST / "protocol.json"
ARMS = ("S", "K", "F")
TASKS = (
    "pydata__xarray-6461",
    "fb-16bb4920f9315250",
    "pytest-dev__pytest-6197",
    "fb-5b4d31044a48da4d",
)
call = old.bind(old.call, GEN=GEN, __file__=__file__)


def prepare():
    ledger = old.read(old.PLAN)
    rows = [pilot.row_for(i) for i in TASKS]
    old.freeze_file(
        PLAN,
        dict(
            rows=rows,
            pilot=list(TASKS),
            arms=list(ARMS),
            team_tokens=5000000,
            ledger=ledger["ledger"],
            cash_ceiling=ledger["cash_ceiling"],
            primary="official resolved, by benchmark; report active delivery and cost separately",
            experience=False,
            opening_team_size=2,
            max_dynamic_members=3,
        ),
    )


def opening(root, row, arm, packet, account, bank):
    if arm == "S":
        return dict(status="single", graph=None, tokens=0)
    return old.bind(pilot.opening_seed, V=V)(root, row, arm, packet, account, bank)


def observer(trail, packet, seed, arm):
    if arm != "S":
        return pilot.make_observer(trail, packet, seed, "K" if arm == "K" else "O0")

    class Single:
        def __init__(self, checkpoint, condition, mode):
            self.checkpoint = checkpoint

        def attach(self, w, rt, task, out, signals, public):
            self.w = trail.world = w
            trail.rt = rt
            w.freeze_worker_graph()
            if w.live_members() != [shared.SIGNER]:
                raise ValueError("Invalid single-worker roster")

        def observe(self, outcome, facts):
            return {}

    return Single


def packet(row):
    pk = pilot.eligible_opening(row)
    # Exactly two initial workers. Runtime membership may change later.
    return {**pk, "candidate_member": {**pk["candidate_member"], "eligible": False}}


def main():
    cmd, *args = sys.argv[1:]
    if cmd == "prepare":
        prepare()
        return
    p = old.read(PLAN)
    if cmd == "go":
        GEN.mkdir(parents=True, exist_ok=True)
        with (GEN / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Zero-cost environment qualification can overlap the paid A queue.
            controls = {}
            for row in p["rows"]:
                iid = row["instance_id"]
                with ThreadPoolExecutor(2) as pool:
                    list(pool.map(lambda m: call("control", iid, m), ("gold", "empty")))
                suffix = (
                    "transport-r2/score.json"
                    if row["benchmark"] == "FeatureBench"
                    else "score.json"
                )
                receipts = [
                    GEN.parents[1] / "scores" / V / m / iid / suffix for m in ("gold", "empty")
                ]
                controls[iid] = all(
                    f.exists() and old.read(f).get("resolved") is expected
                    for f, expected in zip(receipts, (True, False))
                )
                old.save(DEST / "controls.json", controls)
            while True:
                q = experiment.DEST / "queue.json"
                if q.exists() and len(old.read(q)) == len(experiment.TASKS):
                    break
                time.sleep(30)
            if not (experiment.DEST / "single-sdk.json").exists():
                raise ValueError("Single-worker SDK control missing")
            queue = []
            for iid in TASKS:
                result = (
                    old.bind(old.block, GEN=GEN, PLAN=PLAN, call=call)(
                        iid, ARMS, "blocks", 120_000_000_000
                    )
                    if controls[iid]
                    else dict(status="environment_not_admitted")
                )
                queue.append(dict(task=iid, **result))
                old.save(DEST / "queue.json", queue)
        return
    iid, arm = args
    if iid not in TASKS or arm.removesuffix("-delivery") not in (*ARMS, "gold", "empty"):
        raise ValueError(args)
    if cmd in ("official", "control"):
        if pilot.row_for(iid)["benchmark"] == "FeatureBench":
            if pilot.fb_score(iid, arm, V):
                raise RuntimeError("FeatureBench scorer failed")
        elif not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            from score_verified25 import score

            score(iid, arm, V, V, frozen_panel=PLAN)
    elif cmd == "worker" and arm in ARMS:
        old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            ARMS=ARMS,
            freeze=lambda: p,
            opening_seed=opening,
            eligible_opening=packet,
            make_observer=observer,
        )(
            iid,
            arm,
            workflow_module=single if arm == "S" else shared,
            experience=False,
            dynamic_override=arm == "F",
        )
    elif cmd == "score":
        old.bind(
            pilot.score, GEN=GEN, V=V, invoke=call, fb_score=lambda i, m: pilot.fb_score(i, m, V)
        )(iid, arm)
    else:
        raise ValueError(cmd)


if __name__ == "__main__":
    main()
