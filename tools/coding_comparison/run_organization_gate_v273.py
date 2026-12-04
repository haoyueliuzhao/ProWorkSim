"""Three bounded autonomous engineering diagnostics from private copies of archived business worlds."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
from hashlib import sha256
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_osa_closeout_v271 as old
import initial_budget_v266 as cash
import run_managed_coding as managed
from run_offline_scorer_v096 import launch_spec

ROOT = old.ROOT
ART = ROOT / "artifacts/osa-organization-v273"
GEN = old.base.RUN / "generation/osa-organization-v273"
PLAN = ART / "gate-protocol.json"
ARM = "v273-autonomous-world"
IDS = (old.SKLEARN, old.PYLINT, old.SYMPY)
BRIEFS = {
    old.SKLEARN: "Continue the actual work in this team workspace. Inspect what remains for independent review and delivery of the current candidate. Each member makes their own decision using accessible public evidence.",
    old.PYLINT: "Check the public issue about zero versus positive similarity thresholds. Establish whether the same check distinguishes original and current behavior. Revise ineffective checks where appropriate and deliver through the normal interface.",
    old.SYMPY: "Obtain executed public evidence for at least one user-facing CDF behavior in the issue on the current final workspace, or an explicitly tested successor. Distinguish unrelated legacy errors and complete applicable work.",
}


def freeze():
    if PLAN.exists():
        return old.READ(PLAN)
    prior = old.READ(old.ART / "results.json")
    controls = [
        ART / "sdk-controls.json",
        ART / "archived-scikit/workflow.json",
        *[ART / "public-controls" / (t + ".json") for t in (old.PYLINT, old.SYMPY)],
    ]
    if not (
        old.READ(controls[0])["passed"]
        and old.READ(controls[1])["controls"][old.SKLEARN]["scheduled_and_presented"][-1][
            "receipt"
        ]["delivery_id"]
        and all(old.READ(p)["discriminates"] for p in controls[2:])
    ):
        raise RuntimeError("v273 CPU controls not yet eligible")
    ledger = ROOT / old.READ(old.ART / "protocol.json")["ledger"]
    with sqlite3.connect("file:" + str(ledger) + "?mode=ro", uri=True) as db:
        spent, pending = db.execute(
            "select coalesce(sum(case when status='settled' then amount else 0 end),0),sum(case when status='pending' then 1 else 0 end) from calls"
        ).fetchone()
    if pending or spent != prior["spent_account_nanoyuan"]:
        raise RuntimeError("Account opening balance differs from the closed v271 receipt")
    rows, specs = old.rows_and_specs()
    sources = {}
    for task in IDS:
        row = rows[task]
        p = ROOT / row["episode"] / "prepared/world/control/state.json"
        sources[task] = dict(
            row=specs[task],
            episode=row["episode"],
            world_sha256=sha256(p.read_bytes()).hexdigest(),
            tree=row["endpoints"]["code"]["tree"],
            source=row["endpoints"]["code"]["source_reference"],
            public_brief=BRIEFS[task],
        )
    code = {
        str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest()
        for p in (
            Path(__file__).resolve(),
            Path(managed.__file__),
            Path(managed.workflow.__file__),
            Path(managed.policy.__file__),
            ROOT / "src/proworksim/software_work_lifecycle.py",
            ROOT / "src/proworksim/software_delivery_steps.py",
            ROOT / "src/proworksim/software_organization_patch_v262.py",
            ROOT / "src/proworksim/software_work_notices.py",
            ROOT / "tools/public_test_sympy_cases.py",
            ROOT / "tools/coding_comparison/check_public_products_v273.py",
        )
    }
    plan = dict(
        revision="v273-gate-r1",
        cases=sources,
        cpu_controls={
            str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in controls
        },
        code=code,
        arm=ARM,
        model="deepseek-flash",
        thinking=False,
        team_tokens=5_000_000,
        original_spent_nanoyuan=spent,
        available_at_open_nanoyuan=200_000_000_000,
        cash_ceiling_nanoyuan=spent + 200_000_000_000,
        ledger=str(ledger.relative_to(ROOT)),
        selection="All three previously identified delivery gaps. No replacement or automatic repeat after a provider call.",
        mode="Fresh private SDK conversations on an exact archived business world. New gate budget, public issue and diagnostic objective. No old model session or official score injected.",
        criteria={
            old.SKLEARN: "New model-selected handoff of patch-2 from 001 to 002, independent accept on that patch, formal 001 submission on the archived exact product tree, in order.",
            old.PYLINT: "New executed worker-selected public test on the final product (or the unchanged product plus test-only changes) with at least one changed test green on candidate and red on original product and a working positive-threshold control. Inspect test assertions and original failures.",
            old.SYMPY: "New passing public test, linked to the final version or its explicitly identified successor, exercising an issue CDF behavior. Review actual selected assertions, not only a test name.",
        },
        historical_scores_modified=False,
    )
    old.base.save(PLAN, plan)
    return plan


def clone_business_world(w, rt, spec):
    source = ROOT / spec["episode"] / "prepared/world"
    target = Path(w.store.root)
    if not target.resolve().is_relative_to(GEN.resolve()) or source.resolve() == target.resolve():
        raise ValueError("Expected isolated diagnostic destination")
    if sha256((source / "control/state.json").read_bytes()).hexdigest() != spec["world_sha256"]:
        raise ValueError("Archived business state changed")
    for rel in ("workspace", "control/versions", "control/state.json"):
        src = source / rel
        dest = target / rel
        if src.is_dir():
            subprocess.run(["cp", "-a", "--reflink=auto", str(src) + "/.", str(dest)], check=True)
        else:
            shutil.copyfile(src, dest)
    w.state = w.store.load()
    if (
        w.protocol()["terminal"]
        or w._tree_hash(old.A, w.org_current_identity(old.A)) != spec["tree"]
    ):
        raise ValueError("Ineligible final world")
    cut = len(w.state["software_events"])
    with w.store.lock():
        w.restore_evidence()
        w.store.save(w.state)
    rt.sync_members()
    return cut


def worker(task):
    plan = old.READ(PLAN)
    spec = plan["cases"][task]
    row = spec["row"]
    folder = GEN / task
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "gate.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (folder / "episode").exists():
            raise ValueError("Diagnostic identity already has an attempt")
        for f, h in plan["code"].items():
            if sha256((ROOT / f).read_bytes()).hexdigest() != h:
                raise ValueError("Frozen source differs: " + f)
        meter = cash.Meter(
            row,
            ARM,
            plan["team_tokens"],
            path=ROOT / plan["ledger"],
            cash_limit=plan["cash_ceiling_nanoyuan"],
            version=plan["revision"],
        )

        class Gate(managed.Observer):
            def attach(self, w, rt, task_row, out, signals, public_task):
                cut = clone_business_world(w, rt, spec)
                super().attach(w, rt, task_row, out, signals, public_task)
                old.base.save(
                    out / "engineering-start.json",
                    dict(
                        cut=cut,
                        parent=spec["source"],
                        tree=spec["tree"],
                        fresh_sessions=True,
                        organization_version=w.control()["version"],
                        task=task,
                    ),
                )
                for m in rt.labels:
                    rt.policies[m].conversation.send_message(
                        "This is an independent engineering continuation from an existing project world. "
                        "The workspace and public project receipts are present; this is a new private session. "
                        + spec["public_brief"]
                    )

        managed.generate(
            row, folder / "episode", meter, dynamic=True, mode="O2", observer_type=Gate
        )
        ending = old.READ(folder / "episode/result.json")
        rec = dict(
            task=task,
            status=ending["status"],
            termination=ending.get("termination"),
            error=ending.get("error"),
            episode=str((folder / "episode").relative_to(ROOT)),
            usage=cash.usage(task, ARM, path=ROOT / plan["ledger"]),
        )
        old.base.save(ART / "autonomous" / (task + ".json"), rec)
        print(task, rec["status"], rec["termination"], flush=True)


def run():
    plan = old.READ(PLAN)
    GEN.mkdir(parents=True, exist_ok=True)

    def launch(t):
        command, env = launch_spec([str(Path(__file__).resolve()), "worker", t])
        scratch = GEN / "scratch"
        scratch.mkdir(exist_ok=True)
        env["TMPDIR"] = str(scratch)
        with (GEN / (t + ".log")).open("ab") as log:
            return subprocess.run(command, env=env, stdout=log, stderr=log).returncode

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(launch, t): t for t in plan["cases"]}
        status = {}
        for fut in as_completed(futures):
            task = futures[fut]
            status[task] = fut.result()
            old.base.save(GEN / "progress.json", dict(completed=status, time=time.time()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["freeze", "run", "worker"])
    parser.add_argument("task", nargs="?", choices=IDS)
    args = parser.parse_args()
    if args.action == "freeze":
        freeze()
    elif args.action == "worker":
        worker(args.task)
    else:
        run()
