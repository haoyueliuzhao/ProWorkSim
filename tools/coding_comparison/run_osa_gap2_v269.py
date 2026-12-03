"""Two fresh full-task O2 attempts with the repaired assignment and verification contract."""

from pathlib import Path
import sqlite3
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_osa_gap3_v268 as prior
from proworksim.software_assignment_contract import VERSION as CONTRACT
from proworksim.software_fixed_organization_clone_v131 import clone_namespace

base = prior.previous
ROOT = prior.ROOT
IDS = ("mwaskom__seaborn-3069", "django__django-11138")
VERSION, ARM = "osa-gap2-v269", "O2-evidence-v269"
ART, GEN = ROOT / "artifacts" / VERSION, base.RUN / "generation" / VERSION
PROTOCOL = ART / "protocol.json"
EXPECTED_CONTRACT = "assignment-contract-v269"
HISTORY_KEY = "osa_v268"
EXTRA_SOURCES = {
    "src/proworksim/software_public_test_history.py",
    "src/proworksim/software_peer_findings.py",
    "src/proworksim/software_public_test_retention_v203_2_3_r5.py",
}
CONDITION = (
    "One independent fresh full task for each v268 code failure. Same original issue, base, model, "
    "team budget, opening, grader and endpoints. Current O2 assignment, public finding, validation and scheduling corrections. "
    "No previous solution, failure analysis, historical probe or official acceptance material enters the solver."
)
batch = clone_namespace(
    base, __file__=__file__, VERSION=VERSION, ARM=ARM, ART=ART, GEN=GEN, PROTOCOL=PROTOCOL, IDS=IDS
)


def freeze():
    old = base.read(prior.PROTOCOL)
    results = prior.ART / "results.json"
    failures = tuple(
        r["task"] for r in base.read(results)["rows"] if r["endpoints"]["code"]["resolved"] is False
    )
    if failures != IDS or CONTRACT != EXPECTED_CONTRACT or PROTOCOL.exists() or GEN.exists():
        raise ValueError("Unexpected failed-task panel, solver or batch identity")
    rows = [r for r in old["rows"] if r["instance_id"] in IDS]
    with sqlite3.connect(f"file:{ROOT / old['ledger']}?mode=ro", uri=True) as con:
        paid = con.execute(
            "SELECT coalesce(sum(amount),0) FROM calls WHERE status='settled'"
        ).fetchone()[0]
        if con.execute(
            "SELECT 1 FROM calls WHERE status='pending' OR arm=? LIMIT 1", (ARM,)
        ).fetchone():
            raise ValueError("Pending funds or used attempt identity")
    if not paid < old["cash_cap_nanoyuan"] == base.budget.CAP:
        raise ValueError("No available balance under the existing account")
    files = set(old["code"]) | EXTRA_SOURCES | {str(Path(__file__).resolve().relative_to(ROOT))}
    controls = ART / "replay-controls.json"
    plan = {
        **old,
        "version": VERSION,
        "arm": ARM,
        "rows": rows,
        "created": time.time(),
        "solver_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "contract": CONTRACT,
        "concurrent_episodes": len(rows),
        "selector": {
            "path": str(results.relative_to(ROOT)),
            "sha256": base.digest(results),
            "selection": "all official code failures",
        },
        "development_controls": {
            "path": str(controls.relative_to(ROOT)),
            "sha256": base.digest(controls),
        },
        "previous_run": {"path": str(results.relative_to(ROOT)), "sha256": base.digest(results)},
        "condition": CONDITION,
        "opening_spent_nanoyuan": paid,
        "available_at_start_nanoyuan": old["cash_cap_nanoyuan"] - paid,
        "code": {name: base.digest(ROOT / name) for name in sorted(files)},
    }
    (GEN / "scratch").mkdir(parents=True)
    base.save(PROTOCOL, plan)


def summarize(plan):
    data = batch["summarize"](plan)
    old = {r["task"]: r for r in base.read(prior.ART / "results.json")["rows"]}
    for row in data["rows"]:
        last = old[row["task"]]
        row["history"][HISTORY_KEY] = dict(
            code=last["endpoints"]["code"]["resolved"],
            delivery=last["endpoints"]["delivery"]["resolved"],
            submitted=last["endpoints"]["delivery"]["tree"] is not None,
            usage=last["usage"]["usage"],
        )
    base.save(ART / "results.json", data)


def main(arguments):
    action, *args = arguments
    if action == "freeze":
        freeze()
    else:
        plan = base.read(PROTOCOL)
        if action == "run":
            batch["run"](plan)
            summarize(plan)
        elif action == "summarize":
            summarize(plan)
        elif action == "official":
            batch["official"](*args)
        elif action in {"worker", "grade"}:
            row = next(r for r in plan["rows"] if r["instance_id"] == args[0])
            if action == "worker":
                batch["worker"](plan, row)
            else:
                batch["grade"](row)
        else:
            raise ValueError("Unknown batch action")


if __name__ == "__main__":
    main(sys.argv[1:])
