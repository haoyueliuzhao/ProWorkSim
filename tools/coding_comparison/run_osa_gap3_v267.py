"""Fresh revised-O2 retest of the three verified OpenHands-only wins on the original 25-task panel."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
import fcntl
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import initial_budget_v266 as budget
import run_managed_coding as managed
import run_osa_panel25_v265 as original
from run_offline_scorer_v096 import launch_spec
from proworksim.software_fixed_organization_clone_v131 import clone_function

ROOT, RUN = original.ROOT, original.RUN
VERSION = "osa-gap3-v267"
ARM = "O2-revised"
ART = ROOT / "artifacts" / VERSION
GEN = RUN / "generation" / VERSION
PROTOCOL = ART / "protocol.json"
SOURCE = ROOT / "artifacts/osa-full25-v265/protocol.json"
COMPARISON = ROOT / "artifacts/osa-contract-v267/paired25.json"
IDS = ("mwaskom__seaborn-3069", "django__django-11138", "sphinx-doc__sphinx-9230")
read, save, digest = original.read, original.save, original.digest


def freeze(use_balance, independent_cny):
    if PROTOCOL.exists():
        raise ValueError("Protocol already frozen")
    previous = read(SOURCE)
    history = read(COMPARISON)
    rows = [r for r in previous["rows"] if r["instance_id"] in IDS]
    if tuple(r["instance_id"] for r in rows) != IDS or {
        r["task"] for r in history["rows"] if r["pair"] == "only_single"
    } != set(IDS):
        raise ValueError("The frozen comparison and requested tasks differ")
    for r in rows:
        cfg = read(original.checked(r["configuration"]))
        if (cfg["public_task"]["base_commit"], cfg["scorer_request_base"]["image"]["image_id"]) != (
            r["base_commit"],
            r["image_name"],
        ):
            raise ValueError("Frozen task or image does not match")
    GEN.mkdir(parents=True, exist_ok=True)
    (GEN / "scratch").mkdir(exist_ok=True)
    if use_balance:
        ledger = budget.GEN / "cash.sqlite"
        cap = budget.CAP
    else:
        if not independent_cny or independent_cny <= 0:
            raise ValueError("A positive independent cash limit is required")
        limit = independent_cny * 10**9
        if limit != limit.to_integral_value():
            raise ValueError("Cash limit must be representable in nanoyuan")
        ledger = GEN / "cash.sqlite"
        cap = int(limit)
        budget.create(ledger)
    with sqlite3.connect(f"file:{ledger}?mode=ro", uri=True) as conn:
        n, held, paid = conn.execute(
            "SELECT count(CASE WHEN arm=? THEN 1 END),coalesce(sum(CASE WHEN status='pending' THEN amount ELSE 0 END),0),"
            "coalesce(sum(CASE WHEN status='settled' THEN amount ELSE 0 END),0) FROM calls",
            (ARM,),
        ).fetchone()
    if n or held or cap <= paid:
        raise ValueError("Unexpected initial accounting for this batch")
    code = [
        Path(__file__),
        Path(managed.__file__),
        Path(budget.__file__),
        Path(original.__file__),
        HERE / "score_verified25.py",
        ROOT / "tools/run_dynamic_panel_v248.py",
        ROOT / "tools/run_dynamic_panel_v248_2.py",
        *[
            ROOT / "src/proworksim" / (name + ".py")
            for name in (
                "software_assignment_contract",
                "software_assignment_policy",
                "software_stable_history_reference",
                "software_organization_patch_v247",
                "software_organization_patch_v262",
                "software_evidence_v262",
                "software_osa_decision_v264",
                "software_osa_events_v264",
            )
        ],
    ]
    save(
        PROTOCOL,
        dict(
            version=VERSION,
            created=time.time(),
            solver_revision="3709da0",
            rows=rows,
            selector=dict(
                path=str(COMPARISON.relative_to(ROOT)),
                sha256=digest(COMPARISON),
                pair="only_single",
            ),
            baseline_protocol=dict(path=str(SOURCE.relative_to(ROOT)), sha256=digest(SOURCE)),
            condition="One fresh full task per ID, two initial workers, default opening, event-driven revised O2 with the same dynamic membership permissions as v265. Original issue, tree, public requirements, scorer image and targets. No historical patches, scores or diagnoses in model inputs.",
            model=previous["model"],
            thinking=previous["thinking"],
            team_tokens=previous["team_tokens"],
            provider_seed_sent=previous["provider_seed_sent"],
            concurrent_episodes=3,
            concurrent_graders=2,
            endpoints=[
                "locked signer final worktree, official code",
                "last legal submitted version, official delivery",
            ],
            ledger=str(ledger.relative_to(ROOT)),
            cash_cap_nanoyuan=cap,
            opening_spent_nanoyuan=paid,
            available_at_start_nanoyuan=cap - paid,
            account="v266 continued" if use_balance else "independent",
            code={str(f.relative_to(ROOT)): digest(f) for f in code},
        ),
    )


def official(iid, label, revision):
    from score_verified25 import score

    if label not in (ARM, ARM + "-delivery") or revision not in (
        VERSION,
        VERSION + "-locked-retry",
    ):
        raise ValueError("Unexpected scoring identity")
    score(iid, label, revision, generation=VERSION, frozen_panel=PROTOCOL)


def invoke(parts, log):
    command, env = launch_spec([str(Path(__file__).resolve()), *parts])
    env["TMPDIR"] = str(GEN / "scratch")
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as dest:
        return subprocess.run(command, env=env, stdout=dest, stderr=dest).returncode


def worker(plan, row):
    iid = row["instance_id"]
    base = GEN / ARM / iid
    base.mkdir(parents=True, exist_ok=True)
    ledger = ROOT / plan["ledger"]
    meter = budget.Meter(
        row,
        ARM,
        plan["team_tokens"],
        path=ledger,
        cash_limit=plan["cash_cap_nanoyuan"],
        version=VERSION,
    )
    with (base / "generation.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if (base / "generation-status.json").exists():
            return
        for attempt, ep in enumerate((base / "episode", base / "setup-recovery/episode"), 1):
            if not ep.exists():
                managed.generate(row, ep, meter, mode="O2", dynamic=True)
            result_file = ep / "result.json"
            result = (
                read(result_file)
                if result_file.exists()
                else dict(status="technical_unknown", error="No terminal generation receipt")
            )
            billed = budget.usage(iid, ARM, path=ledger)
            if result["status"] == "closed" or any(s in billed for s in ("settled", "pending")):
                break
            cleanup = ep / "actor/cleanup.json"
            if not cleanup.is_file() or not read(cleanup).get("owned_actor_removed"):
                break
        save(
            base / "generation-status.json",
            dict(
                task=iid,
                attempt=attempt,
                episode=str(ep.relative_to(ROOT)),
                **{
                    k: result[k]
                    for k in (
                        "status",
                        "prefix_tokens",
                        "logical_tokens",
                        "termination",
                        "error",
                        "started",
                        "finished",
                        "cleanup_errors",
                    )
                    if k in result
                },
                usage=billed,
            ),
        )


def grade(row):
    # Scope the exact v265 candidate export, identical-tree reuse and locked-candidate retry to this batch.
    namespace = {**vars(original), "GEN": GEN, "METHOD": ARM, "VERSION": VERSION, "invoke": invoke}
    for fn in (original.predictions, original.grade_one, original.assess):
        namespace[fn.__name__] = clone_function(fn, namespace)
    namespace["assess"](row)


def summarize(plan):
    from report_osa_panel25_v265 import collect_calls, test_details

    previous = {r["task"]: r for r in read(COMPARISON)["rows"]}
    queue = read(ART / "queue-closed.json")
    rows = []
    ledger = ROOT / plan["ledger"]
    for iid in IDS:
        base = GEN / ARM / iid
        state_path = base / "generation-status.json"
        state = read(state_path) if state_path.exists() else {}
        episode = ROOT / state["episode"] if state.get("episode") else base / "episode"
        endpoints = read(base / "endpoints.json") if (base / "endpoints.json").is_file() else {}
        accounting = budget.usage(iid, ARM, path=ledger)
        paid = accounting.get("settled", {})
        physical, _ = collect_calls(episode)
        usage = physical["usage"]
        if (usage.get("total_tokens", 0), usage.get("peak_cost_nanoyuan", 0)) != (
            paid.get("tokens", 0),
            paid.get("nanoyuan", 0),
        ):
            raise ValueError(f"Provider usage differs from the cash ledger for {iid}")
        if state.get("status") == "closed" and (
            state.get("prefix_tokens") != 0 or state["logical_tokens"] != paid.get("tokens")
        ):
            raise ValueError(f"Generation did not reconcile to a fresh full task for {iid}")
        raw = read(episode / "result.json") if (episode / "result.json").is_file() else {}
        orders_file = episode / "assignment-ledger.json"
        orders = read(orders_file) if orders_file.is_file() else None
        work = None
        if isinstance(orders, list):
            products = [p for order in orders for p in order["artifacts"]]
            work = dict(
                assignments=len(orders),
                formed=len(products),
                adopted=sum(bool(p["adoptions"]) for p in products),
                validated=sum(bool(p["verification_ids"]) for p in products),
            )
        code = endpoints.get("code", {})
        old = previous[iid]
        cleanup = episode / "actor/cleanup.json"
        rows.append(
            dict(
                task=iid,
                generation=state.get("status"),
                termination=state.get("termination"),
                error=state.get("error"),
                endpoints=endpoints,
                official_code=test_details(code, iid),
                usage=physical,
                accounting=accounting,
                decisions=Counter(d["status"] for d in raw.get("decisions", [])),
                products=work,
                orders_file=str(orders_file.relative_to(ROOT)) if orders_file.exists() else None,
                episode=str(episode.relative_to(ROOT)),
                history={
                    k: dict(
                        code=old[k]["code"], delivery=old[k].get("delivery"), usage=old[k]["usage"]
                    )
                    for k in ("single", "osa")
                },
                actor_removed=read(cleanup).get("owned_actor_removed")
                if cleanup.is_file()
                else None,
            )
        )
    with budget.db(ledger) as con:
        account = dict(con.execute("SELECT status,sum(amount) FROM calls GROUP BY status"))
    result = dict(
        version=VERSION,
        rows=rows,
        queue=queue,
        account=plan["account"],
        opening_spent_nanoyuan=plan["opening_spent_nanoyuan"],
        cash_cap_nanoyuan=plan["cash_cap_nanoyuan"],
        spent_this_batch_nanoyuan=sum(
            r["accounting"].get("settled", {}).get("nanoyuan", 0) for r in rows
        ),
        spent_account_nanoyuan=account.get("settled", 0),
        pending_account_nanoyuan=account.get("pending", 0),
        remaining_account_nanoyuan=plan["cash_cap_nanoyuan"] - sum(account.values()),
    )
    save(ART / "results.json", result)
    return result


def run(plan):
    for path, expected in plan["code"].items():
        if digest(ROOT / path) != expected:
            raise ValueError(f"Frozen execution code changed: {path}")
    tasks = [r["instance_id"] for r in plan["rows"]]
    start = time.time()
    with (
        (GEN / "queue.lock").open("a") as guard,
        ThreadPoolExecutor(3) as workers,
        ThreadPoolExecutor(2) as graders,
    ):
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        jobs = {
            workers.submit(invoke, ["worker", t], GEN / ARM / t / "generation.log"): t
            for t in tasks
        }
        scores = {}
        exceptions = {}
        for job in as_completed(jobs):
            iid = jobs[job]
            status = GEN / ARM / iid / "generation-status.json"
            rc = job.result()
            if status.exists() and read(status)["status"] == "closed":
                scores[graders.submit(invoke, ["grade", iid], GEN / ARM / iid / "grading.log")] = (
                    iid
                )
            else:
                exceptions[iid] = dict(
                    stage="generation",
                    returncode=rc,
                    error=read(status).get("error")
                    if status.exists()
                    else "missing generation receipt",
                )
        for job in as_completed(scores):
            iid = scores[job]
            rc = job.result()
            receipt = GEN / ARM / iid / "endpoints.json"
            if (
                rc
                or not receipt.is_file()
                or not all(type(v.get("resolved")) is bool for v in read(receipt).values())
            ):
                exceptions[iid] = dict(stage="scoring", returncode=rc)
        save(
            ART / "queue-closed.json",
            dict(started=start, finished=time.time(), tasks=tasks, exceptions=exceptions),
        )
        print("Completed queue", exceptions, flush=True)


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "freeze":
        parser = argparse.ArgumentParser()
        funds = parser.add_mutually_exclusive_group(required=True)
        funds.add_argument("--carry-v266", action="store_true")
        funds.add_argument("--independent-cny", type=Decimal)
        args = parser.parse_args(sys.argv[2:])
        freeze(args.carry_v266, args.independent_cny)
    else:
        plan = read(PROTOCOL)
        if action == "run":
            run(plan)
            summarize(plan)
        elif action == "summarize":
            summarize(plan)
        else:
            row = next(r for r in plan["rows"] if r["instance_id"] == sys.argv[2])
            if action == "worker":
                worker(plan, row)
            elif action == "grade":
                grade(row)
            elif action == "official":
                official(*sys.argv[2:])
            else:
                raise ValueError("Unknown run action")
