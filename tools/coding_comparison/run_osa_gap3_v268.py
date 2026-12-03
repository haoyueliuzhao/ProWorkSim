"""Rerun the same three full tasks with the v268 coordination contract and v266 cash ceiling."""

from pathlib import Path
import sqlite3
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_osa_gap3_v267 as previous
from proworksim.software_assignment_contract import VERSION as CONTRACT
from proworksim.software_fixed_organization_clone_v131 import clone_namespace

VERSION = "osa-gap3-v268"
ARM = "O2-coordination-v268"
ROOT = previous.ROOT
ART = ROOT / "artifacts" / VERSION
GEN = previous.RUN / "generation" / VERSION
PROTOCOL = ART / "protocol.json"
REFERENCE = previous.ART / "results.json"
batch = clone_namespace(
    previous, __file__=__file__, VERSION=VERSION, ARM=ARM, ART=ART, GEN=GEN, PROTOCOL=PROTOCOL
)


def freeze():
    old = previous.read(previous.PROTOCOL)
    if PROTOCOL.exists() or GEN.exists():
        raise ValueError("Batch identity already exists")
    if (
        tuple(r["instance_id"] for r in old["rows"]) != previous.IDS
        or CONTRACT != "assignment-contract-v268"
    ):
        raise ValueError("Task panel or solver contract changed")
    for row in old["rows"]:
        cfg = previous.read(previous.original.checked(row["configuration"]))
        if (cfg["public_task"]["base_commit"], cfg["scorer_request_base"]["image"]["image_id"]) != (
            row["base_commit"],
            row["image_name"],
        ):
            raise ValueError("Original task or scoring image changed")
    with sqlite3.connect(f"file:{ROOT / old['ledger']}?mode=ro", uri=True) as conn:
        paid = conn.execute(
            "SELECT coalesce(sum(amount),0) FROM calls WHERE status='settled'"
        ).fetchone()[0]
        if conn.execute(
            "SELECT 1 FROM calls WHERE status='pending' OR arm=? LIMIT 1", (ARM,)
        ).fetchone():
            raise ValueError("Unsettled calls or a reused attempt identity")
    if not paid < old["cash_cap_nanoyuan"] == previous.budget.CAP:
        raise ValueError("The existing cash cap cannot admit a new request")
    files = set(old["code"]) | {
        str(Path(__file__).resolve().relative_to(ROOT)),
        "tools/public_test_django_cases.py",
        "src/proworksim/software_work_notices.py",
        "src/proworksim/software_work_scope.py",
        "src/proworksim/software_work_test_evidence.py",
        "src/proworksim/software_osa_decision_v263.py",
        "src/proworksim/software_delegation_actor_v203_3_3_r2.py",
    }
    plan = {
        **old,
        "version": VERSION,
        "arm": ARM,
        "created": time.time(),
        "solver_revision": "1bb54825cdd3915355348d11b51c3af63e1cd51f",
        "contract": CONTRACT,
        "previous_run": {
            "path": str(REFERENCE.relative_to(ROOT)),
            "sha256": previous.digest(REFERENCE),
        },
        "condition": "One new complete dynamic O2 run per original issue, two initial workers, no checkpoint. "
        "The v268 file and message contract, case evidence and signer priority are active. "
        "Task, models, budgets, official grader and candidate-export rules match v267.",
        "opening_spent_nanoyuan": paid,
        "available_at_start_nanoyuan": old["cash_cap_nanoyuan"] - paid,
        "code": {name: previous.digest(ROOT / name) for name in sorted(files)},
    }
    (GEN / "scratch").mkdir(parents=True)
    previous.save(PROTOCOL, plan)
    print(
        f"Frozen {len(plan['rows'])} tasks; {plan['available_at_start_nanoyuan'] / 1e9:.8f} CNY available",
        flush=True,
    )


def summarize(plan):
    result = batch["summarize"](plan)
    prior_rows = {r["task"]: r for r in previous.read(REFERENCE)["rows"]}
    for row in result["rows"]:
        prior = prior_rows[row["task"]]
        row["history"]["osa_v267"] = dict(
            code=prior["endpoints"]["code"]["resolved"],
            delivery=prior["endpoints"]["delivery"]["resolved"],
            submitted=prior["endpoints"]["delivery"]["tree"] is not None,
            usage=prior["usage"]["usage"],
        )
    previous.save(ART / "results.json", result)


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "freeze":
        freeze()
    else:
        plan = previous.read(PROTOCOL)
        if action == "run":
            batch["run"](plan)
            summarize(plan)
        elif action == "summarize":
            summarize(plan)
        else:
            row = next(r for r in plan["rows"] if r["instance_id"] == args[0])
            if action == "worker":
                batch["worker"](plan, row)
            elif action == "grade":
                batch["grade"](row)
            elif action == "official":
                batch["official"](*args)
            else:
                raise ValueError("Unknown batch action")
