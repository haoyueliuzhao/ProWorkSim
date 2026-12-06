"""Four registered Verified task triples with a common one-step completion contract."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
from pathlib import Path
import sys
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_pilot_v294 import (
    ROOT,
    BANK,
    ARMS,
    TEAM,
    digest,
    identity,
    freeze_file,
    read,
    save,
    eligible_opening,
)
from run_experience25_v295 import bind, observe
import run_organization_pilot_v294 as pilot
from initial_budget_v266 import create, db
from run_offline_scorer_v096 import launch_spec
from proworksim import software_candidate_finish as workflow

V = "osa-common-workflow-v300"
DEST = ROOT / "artifacts" / V
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
PLAN = DEST / "protocol.json"
LEDGER = GEN / "cash.sqlite"


def freeze():
    if PLAN.exists():
        return read(PLAN)
    base = read(ROOT / "artifacts/osa-task-evolution-v294/protocol.json")
    old = read(ROOT / "artifacts/osa-original25-online-v299/protocol.json")
    prior = set(base["pilot"]) | set(old["pilot"])
    rows = []
    repos = set()
    for r in base["rows"]:
        if r["benchmark"] != "Verified" or r["instance_id"] in prior or r["repo"] in repos:
            continue
        row = dict(r, exposure="one", pilot=True)
        pk = eligible_opening(r)
        row["input_sha256"] = identity(pk)
        freeze_file(DEST / "inputs" / (r["instance_id"] + ".json"), pk)
        rows.append(row)
        repos.add(r["repo"])
        if len(rows) == 4:
            break
    if len(rows) != 4:
        raise ValueError("Four distinct repositories required")
    bank = read(ROOT / old["frozen_case_bank"])
    # v296's generic verdict-only product cannot distinguish substantive behavior verification
    # from approval mandated by the retired contract. Retain the original cases for audit.
    usable = [c for c in bank if c["expected"].get("artifact") != "version-bound verdict"]
    freeze_file(
        DEST / "experience-contract.json",
        dict(
            source=old["frozen_case_bank"],
            source_digest=identity(bank),
            applies_to=workflow.VERSION,
            excluded=[c["id"] for c in bank if c not in usable],
            reason="generic approval verdict without a specified behavior",
            selected_ids=[c["id"] for c in usable],
        ),
    )
    plan = dict(
        version=V,
        contract=workflow.VERSION,
        rows=rows,
        pilot=[r["instance_id"] for r in rows],
        arms=list(ARMS),
        team_tokens=TEAM,
        experience_bank_sha256=digest(BANK),
        bank_identity=identity(usable),
        model="DeepSeek Flash nonthinking",
        context="common T1",
        ledger=str(LEDGER.relative_to(ROOT)),
        cash_ceiling=150_000_000_000,
        reserve_per_triple=120_000_000_000,
        first_gate="all three generated and scored or technically classified, independent of score direction",
        sampling="first four previously unstarted Verified rows in v294 order; distinct repositories; exclude v295–299 panel",
        recovery="same locked patch may be rescored for an evaluator incident; no new paid attempt automatically",
        code_endpoint="predeclared final member_001 integration tree",
        delivery_endpoint="explicit finish and official resolution",
    )
    GEN.mkdir(exist_ok=True, parents=True)
    create(LEDGER)
    freeze_file(PLAN, plan)
    return plan


def invoke(cmd, iid, arm):
    command, env = launch_spec([str(Path(__file__).resolve()), cmd, iid, arm])
    logs = GEN / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    scratch = GEN / "scratch"
    scratch.mkdir(exist_ok=True)
    env["TMPDIR"] = str(scratch)
    with (logs / f"{cmd}-{iid}-{arm}.log").open("ab") as f:
        return subprocess.run(command, env=env, cwd=ROOT, stdout=f, stderr=f).returncode


def row(iid):
    return next(r for r in read(PLAN)["rows"] if r["instance_id"] == iid)


def packet(r):
    pk = read(DEST / "inputs" / (r["instance_id"] + ".json"))
    if identity(pk) != r["input_sha256"]:
        raise ValueError("Public input identity changed")
    return pk


def bank():
    p = read(DEST / "experience-contract.json")
    original = read(ROOT / p["source"])
    records = [c for c in original if c["id"] in p["selected_ids"]]
    if identity(records) != read(PLAN)["bank_identity"]:
        raise ValueError("Experience changed")
    return records


def worker(iid, arm):
    if arm not in ARMS or (not (GEN / "blocks" / (iid + ".json")).is_file()):
        raise ValueError("Unadmitted worker")
    run = bind(
        pilot.branch,
        V=V,
        GEN=GEN,
        freeze=freeze,
        row_for=row,
        eligible_opening=packet,
        cases=bank,
        opening_seed=bind(pilot.opening_seed, V=V),
        make_observer=observe,
    )
    run(iid, arm, workflow_module=workflow)


def grade(iid, arm):
    bind(pilot.score, V=V, GEN=GEN, row_for=row, invoke=invoke)(iid, arm)


def totals():
    with db(LEDGER) as conn:
        return dict(conn.execute("select status,sum(amount) from calls group by status"))


def go():
    plan = freeze()
    if not (DEST / "controls.json").is_file():
        raise ValueError("Missing preflight")
    admission = read(ROOT / "artifacts/osa-experience-v275/environment-controls.json")
    ok = {r["task"] for r in admission["rows"] if r["admitted"]}
    if not set(plan["pilot"]) <= ok:
        raise ValueError("Missing official environment control")
    with (
        (GEN / "queue.lock").open("a") as lock,
        ThreadPoolExecutor(3) as gen,
        ThreadPoolExecutor(2) as scores,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for iid in plan["pilot"]:
            block = GEN / "blocks" / (iid + ".json")
            cost = totals()
            spent = sum(cost.values())
            if not block.exists():
                if plan["cash_ceiling"] - spent < plan["reserve_per_triple"]:
                    save(
                        GEN / "stop.json",
                        dict(
                            task=iid,
                            reason="insufficient_complete_triple",
                            available_nano=plan["cash_ceiling"] - spent,
                        ),
                    )
                    break
                freeze_file(
                    block,
                    dict(
                        task=iid,
                        cap=spent + plan["reserve_per_triple"],
                        reserved=plan["reserve_per_triple"],
                    ),
                )
            jobs = {a: gen.submit(invoke, "worker", iid, a) for a in ARMS}
            grading = []
            for a, job in jobs.items():
                rc = job.result()
                record = GEN / a / iid / "generation-status.json"
                if rc or not record.exists():
                    raise RuntimeError(f"{iid}/{a} missing exit record")
                if (
                    read(record)["status"] == "closed"
                    or (GEN / a / iid / "episode/candidate-lock.json").exists()
                ):
                    grading.append(scores.submit(invoke, "score", iid, a))
            for j in grading:
                if j.result():
                    raise RuntimeError("Scorer failed; resume with saved candidates")
            if iid == plan["pilot"][0]:
                for a in ARMS:
                    res = GEN / a / iid / "endpoints.json"
                    if not res.exists() or type(read(res)["code"]["resolved"]) != bool:
                        raise RuntimeError(
                            "First triple has an incomplete technical chain; inspect before further admission"
                        )
        save(GEN / "queue-ended.json", dict(account=totals()))


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "freeze":
        freeze()
    elif command == "worker":
        worker(*args)
    elif command == "score":
        grade(*args)
    elif command == "go":
        go()
    elif command == "official":
        from score_verified25 import score

        f = GEN.parents[1] / "scores" / V / args[1] / args[0] / "score.json"
        if not f.exists():
            score(args[0], args[1], V, V, frozen_panel=PLAN)
    else:
        raise ValueError(command)
