"""Sealed recovery of failed v330 I/D episodes. No opening resampling or score selection."""

from pathlib import Path
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from report_local_v318 import read
from run_local_v323 import configure
from proworksim import software_team_v329 as team

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]


WORK = ROOT / "runs/local-v330r1"
ART = ROOT / "artifacts/local-v330r1"
BASE = ROOT / "artifacts/local-v330/protocol.json"
FROZEN = ART / "plan.json"
PROFILE = "osa-local-v330"
GEN = WORK / "generation" / PROFILE
PARENT = ROOT / "runs/local-v330/generation"
BEFORE = read(BASE)
TEST_FAILURE = "Selected tests lost their role, source, call or lifetime identity"
PLAN_FAILURE = "Opening duties or recipients changed after compilation"


def resolve(run, iid):
    packet = run.b.packet(run.ROWS[iid])
    original = read(PARENT / "openings/Q" / iid / "seed.json")
    if original["model"] != "Q" or original["input_hash"] != run.old.identity(packet):
        raise ValueError("Source packet mismatch")
    plan = team.construct(packet, run.b.r.base.graph(packet), original["selection"])
    stable = json.loads(json.dumps(plan))
    restored, ops = team.opening.compile_plan(packet, stable)
    receipt = read(PARENT / "Q-I" / iid / "episode/opening-contract.json")["receipt"]
    if plan != restored or ops != receipt["operations"]:
        raise ValueError("Changed executable opening")
    # Only the erroneous duplicate annotations may differ from the old seed.
    prior = json.loads(json.dumps(original["graph"]))
    for package, fixed in zip(prior["packages"], plan["packages"], strict=True):
        if any(d not in package["support"] for d in fixed["support"]):
            raise ValueError("Unexpected support change")
        package["support"] = fixed["support"]
    if prior != plan:
        raise ValueError("Unexpected graph change")
    return dict(original, graph=stable)


def build(run):
    records = []
    seeds = {}
    for iid in BEFORE["pilot"]:
        for arm in ("Q-I", "Q-D"):
            base = PARENT / arm / iid
            s = read(base / "generation-status.json", {})
            if s.get("status") != "technical_unknown":
                continue
            ep = base / "episode"
            if not read(ep / "actor/cleanup.json", {}).get("owned_actor_removed"):
                raise ValueError("Prior actor still outstanding")
            if arm == "Q-I":
                error = read(ep / "transport-fault.json")["reason"]["message"]
                probe = read(ART / (iid + ".json"))
                if TEST_FAILURE not in error or not all(
                    probe[k] for k in ("executed", "wrong_turn_rejected", "removed")
                ):
                    raise ValueError("Unqualified original test request")
            elif PLAN_FAILURE not in s["error"] or read(base / "local-calls.json", []):
                raise ValueError("Different failure or worker already sampled")
            seeds[iid] = resolve(run, iid)
            records.append(
                dict(
                    task=iid,
                    arm=arm,
                    original=run.old.digest(base / "generation-status.json"),
                    seed=run.old.identity(seeds[iid]),
                    calls_before=len(read(base / "local-calls.json", [])),
                    original_tokens=s["logical_tokens"],
                    operations=run.old.identity(
                        read(PARENT / "Q-I" / iid / "episode/opening-contract.json")["receipt"][
                            "operations"
                        ]
                    ),
                )
            )
    if len(records) != 10 or len(seeds) != 6 or sum(x["arm"] == "Q-I" for x in records) != 4:
        raise ValueError("Only the original six D and four I incidents qualify")
    paths = [
        BASE,
        HERE,
        HERE.with_name("queue_local_v330r1.py"),
        HERE.with_name("check_local_v330r1.py"),
        HERE.with_name("check_opening_experience_v296.py"),
        ROOT / "tools/run_managed_coding.py",
        ROOT / "src/proworksim/software_delegation_actor_v203_3_3_r2.py",
        ROOT / "src/proworksim/software_benchmark_managed_actor_v203_2_3_r5.py",
    ]
    paths.extend(ART / (r["task"] + ".json") for r in records if r["arm"] == "Q-I")
    return dict(
        note="Independent I recoveries. D first worker runs. Prior attempts retained. One attempt per listed identity. Same v330 inference and grading in a new directory. No new opening calls.",
        jobs=records,
        source={str(p.relative_to(ROOT)): run.old.digest(p) for p in paths},
    ), seeds


def audit(run):
    plan = read(FROZEN)
    for name, h in plan["source"].items():
        if run.old.digest(ROOT / name) != h:
            raise ValueError("Repair changed: " + name)
    for name, h in BEFORE["sources"].items():
        if not any(
            p.is_file() and run.old.digest(p) == h
            for p in (HERE.parent / name, ROOT / "src/proworksim" / name, BASE.parent / name)
        ):
            raise ValueError("Inherited source drift: " + name)
    return plan


def launch(run, iid, arm, record):
    original = team.workflow

    def workflow(*args):
        stack = original(*args)
        stack.public_test_pool = team.POOL
        return stack

    def opening(row, pk, group):
        if group != arm or row["instance_id"] != iid:
            raise ValueError("Foreign task")
        seed = read(ART / "openings" / (iid + ".json"))
        if run.old.identity(seed) != record["seed"] or run.old.identity(pk) != seed["input_hash"]:
            raise ValueError("Changed locked seed")
        _, ops = team.opening.compile_plan(pk, seed["graph"])
        if run.old.identity(ops) != record["operations"]:
            raise ValueError("Activation drift")
        return seed

    class Meter(run.local.Meter):
        def __init__(self, *args):
            super().__init__(*args)
            self.slot = f"local-v330r1:{arm}:{iid}"

    local = SimpleNamespace(**{**vars(run.local), "Meter": Meter})
    revised = SimpleNamespace(**{**vars(team), "workflow": workflow})
    run.old.bind(run.generate, GEN=GEN, opening=opening, team=revised, local=local)(iid, arm)


def main():
    cmd, *args = sys.argv[1:]
    run = configure("v330")
    if cmd == "freeze":
        plan, seeds = build(run)
        (ART / "openings").mkdir(exist_ok=True)
        for iid, seed in seeds.items():
            run.old.freeze_file(ART / "openings" / (iid + ".json"), seed)
        run.old.freeze_file(FROZEN, plan)
    plan = audit(run)
    if cmd in ("freeze", "verify"):
        print("Verified", len(plan["jobs"]), "independent identities")
        return
    run.local.WORK = WORK
    if cmd == "probe":
        import check_thinking_v326 as thinking

        run.local.configure("Q")
        run.local.ROUTES["Q-A"] = (None, "Q")
        for i in range(int(args[0])):
            path = WORK / f"runtime-Q-{i}" / "thinking-probe"
            path.mkdir(mode=0o700)
            result = thinking.trial(i, path)
            assert result["observed"] and result["enabled"] and result["tool_ok"]
            run.local.dump(path / "result.json", result)
        return
    iid, method = args
    arm = method.removesuffix("-delivery")
    record = next(r for r in plan["jobs"] if r["task"] == iid and r["arm"] == arm)
    if cmd == "worker" and method == arm:
        run.local.REPLICA = read(WORK / "deployment.json")["replica"][iid]
        return launch(run, iid, arm, record)
    if cmd not in ("score", "official"):
        raise ValueError("Unregistered command")
    # Preserve the admitted grading recipe and isolate all predictions, logs and cache keys.
    import score_verified25
    from batch_local_v318 import invoke

    score_verified25.RUN = WORK
    call = run.old.bind(invoke, GEN=GEN, RUNNER=HERE)
    run.old.bind(run.score, GEN=GEN, invoke=call, PLAN=BASE, V=PROFILE)()


if __name__ == "__main__":
    main()
