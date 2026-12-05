"""Stage and score eligible paired continuations, and summarize physical versus inherited usage."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import fcntl
import json
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_pilot_v294 import (
    V,
    ROOT,
    DEST,
    GEN,
    ARMS,
    freeze,
    read,
    save,
    freeze_file,
    identity,
)
from run_organization_pilot_v294 import invoke


def optional(path, default=None):
    return read(path) if path.exists() else default


def pair_trials():
    p = freeze()
    if not (GEN / "queue.json").exists():
        raise RuntimeError("Main admissions have not settled")
    decisions = []
    with (GEN / "pair.lock").open("a") as guard, ThreadPoolExecutor(2) as workers:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for iid in p["pilot"]:
            ep = GEN / "OE" / iid / "episode"
            cut = ep / "first-eligible"
            b = optional(cut / "boundary.json")
            if not b:
                decisions.append(
                    dict(
                        task=iid,
                        status="no_restorable_eligible_site",
                        capture_error=optional(cut / "capture-error.json"),
                    )
                )
                continue
            # Never use the subsequent decision or score to select a checkpoint.
            potential = ep / "decisions" / f"{b['step']:04d}" / "state.json"
            if not potential.exists() or not read(potential)["candidates"]:
                decisions.append(dict(task=iid, status="missing_native_eligible_decision"))
                continue
            from check_organization_fork_v294 import probe

            try:
                control = probe(iid)
            except Exception as err:
                decisions.append(
                    dict(task=iid, status="restore_control_unavailable", reason=repr(err))
                )
                continue
            if not control["equivalent"]:
                decisions.append(
                    dict(
                        task=iid,
                        status="restore_control_unavailable",
                        proof=str((DEST / "zero-api-forks" / (iid + ".json")).relative_to(ROOT)),
                    )
                )
                continue
            state = read(potential)
            manifest = read(cut / "checkpoint/manifest.json")
            amount = b["remaining_team_tokens"] * 8000 * 2
            block = GEN / "pair-blocks" / (iid + ".json")
            if not block.exists():
                with sqlite3.connect(f"file:{ROOT / p['ledger']}?mode=ro", uri=True) as db:
                    paid, held = db.execute(
                        "select coalesce(sum(case when status='settled' then amount else 0 end),0),coalesce(sum(case when status='pending' then amount else 0 end),0) from calls"
                    ).fetchone()
                if p["cash_ceiling"] - paid - held < amount:
                    decisions.append(
                        dict(task=iid, status="insufficient_complete_pair", required_nano=amount)
                    )
                    continue
                freeze_file(
                    block,
                    dict(
                        task=iid,
                        cap=paid + held + amount,
                        reserved=amount,
                        manifest=manifest["identity"],
                        state=identity(state),
                    ),
                )
            arms = ["OE-KEEP", "OE-ADAPT"]
            list(workers.map(lambda a: invoke("worker", iid, a), arms))
            scoreable = [
                a
                for a in arms
                if optional(GEN / a / iid / "generation-status.json", {}).get("status") == "closed"
            ]
            list(workers.map(lambda a: invoke("score", iid, a), scoreable))
            decisions.append(dict(task=iid, status="dispatched", manifest=manifest["identity"]))
            save(GEN / "pair-queue.json", decisions)
        save(GEN / "pair-queue.json", decisions)


def summarize():
    p = freeze()
    rows = []
    local = []
    with sqlite3.connect(f"file:{ROOT / p['ledger']}?mode=ro", uri=True) as db:
        accounts = {}
        for rid, task, arm, status, tokens, amount, raw in db.execute(
            "select id,task,arm,status,tokens,amount,usage from calls where arm glob ?", (V + "-*",)
        ):
            key = (task, arm.removeprefix(V + "-").removesuffix("-opening"))
            c = accounts.setdefault(key, Counter())
            c[status] += 1
            if status == "settled":
                u = json.loads(raw)
                c.update(
                    tokens=tokens,
                    nano_yuan=amount,
                    prompt=u["prompt_tokens"],
                    completion=u["completion_tokens"],
                )
            elif status == "pending":
                c["reserved_nano_yuan"] += amount
    for iid in p["pilot"]:
        for arm in (*ARMS, "OE-KEEP", "OE-ADAPT"):
            root = GEN / arm / iid
            ep = root / "episode"
            result = optional(root / "generation-status.json", {})
            op = optional(root / "opening.json", {})
            if arm.startswith("OE-") and not root.exists():
                continue
            accounts_row = accounts.get((iid, arm), {})
            hist = [read(f) for f in sorted((ep / "decisions").glob("*/decision.json"))]
            ass = optional(ep / "assignment-ledger.json", [])
            for assignment in ass if isinstance(ass, list) else []:
                local.append(
                    dict(
                        task=iid,
                        arm=arm,
                        assignment=assignment,
                        novelty="requires evidence of prior knowledge; final success alone does not attribute value",
                    )
                )
            start = optional(root / "started.json", {})
            end = optional(ep / "result.json", {})
            rows.append(
                dict(
                    task=iid,
                    arm=arm,
                    status=result.get("status", "in_progress" if start else "not_started"),
                    error=result.get("error"),
                    benchmark=next(r["benchmark"] for r in p["rows"] if r["instance_id"] == iid),
                    opening=op.get("status"),
                    initial_members=op.get("graph", {}).get("members"),
                    end_members=result.get("active_final"),
                    decisions=Counter(v["status"] for v in hist),
                    physical=accounts_row,
                    logical_tokens=result.get("logical_tokens"),
                    inherited=optional(root / "inherited-prefix.json"),
                    elapsed_s=end.get("finished", 0) - start["time"]
                    if end.get("finished") and start
                    else None,
                    endpoints=optional(root / "endpoints.json"),
                    fork_proof=optional(root / "fork-equivalence.json"),
                )
            )
    total = sum((Counter(c) for c in accounts.values()), Counter())
    summary = dict(
        measured_at_unix=time.time(),
        rows=rows,
        physical=total,
        usable_after_pending_nano=200_000_000_000
        - total["nano_yuan"]
        - total["reserved_nano_yuan"],
        groups={},
        audit_sample=p["audit_sample"],
        pairs=optional(GEN / "pair-queue.json", []),
    )
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        result = {}
        for k in ("code", "delivery"):
            vals = [(r["endpoints"] or {}).get(k, {}).get("resolved") for r in group]
            result[k] = dict(
                resolved=vals.count(True),
                failed=vals.count(False),
                unknown_or_pending=vals.count(None),
                planned=len(group),
            )
        c = sum((Counter(r["physical"]) for r in group), Counter())
        result.update(
            total_tokens=c["tokens"],
            cost_nano=c["nano_yuan"],
            cost_per_correct_delivery_nano=c["nano_yuan"] / result["delivery"]["resolved"]
            if result["delivery"]["resolved"] and not result["delivery"]["unknown_or_pending"]
            else None,
        )
        summary["groups"][arm] = result
    # Each published snapshot states whether it is final so a partial result cannot masquerade as an endpoint.
    summary["complete_main_panel"] = all(
        r["endpoints"]
        and all(type(r["endpoints"][k].get("resolved")) is bool for k in ("code", "delivery"))
        for r in rows
        if r["arm"] in ARMS
    )
    save(GEN / "live-summary.json", summary)
    save(GEN / "local-outcomes.json", local)
    return summary


if __name__ == "__main__":
    if sys.argv[1:] == ["after-main"]:
        # Native systemd unit is independent of the terminal, and occupies no GPU while awaiting the main run.
        with (GEN / "coordinator.lock").open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            from audit_organization_pilot_v294 import close

            for task in freeze()["pilot"]:
                for arm in ARMS:
                    work = GEN / arm / task
                    if (
                        optional(work / "generation-status.json", {}).get("status") == "closed"
                        and not (work / "endpoints.json").exists()
                    ):
                        invoke("score", task, arm)
            close()
            pair_trials()
            close()
    v = summarize()
    print(dict(physical=v["physical"], groups=v["groups"], complete=v["complete_main_panel"]))
