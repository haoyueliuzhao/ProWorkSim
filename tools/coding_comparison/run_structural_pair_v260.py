"""One prespecified complete repository pair from the first real two-package checkpoint."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import fcntl
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_structural_v260 as panel
import run_osa_coverage_pair as cash
import run_dynamic_panel_v248_2 as repair
from proworksim import software_osa_structural_v260 as policy
from proworksim.software_fair_delivery_v245 import NOTICE
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_osa_delivery_ready import DeliveryReadyExecution

ROOT = panel.ROOT
V = "osa-structural-pair-v260"
OUT = cash.RUN / "generation" / V
ART = ROOT / "artifacts" / V
SOURCE = ROOT / "runs/software-benchmark-v222/paired4-r1/task-00/PREFIX"
ARMS = ("existing", "expanded")
read, save = panel.read, panel.save


def register():
    if (ART / "protocol.json").exists():
        raise ValueError("Already registered")
    spec = read(ROOT / "artifacts/software-benchmark-v222/protocol-r1/candidate-tasks.json")
    row = next(r for r in spec["rows"] if r["index"] == 0)
    manifest = read(SOURCE / "checkpoint/manifest.json")
    assert (
        row["instance_id"] == "django__django-13516"
        and manifest["identity"]
        == "1a9557829d56aab5f48dc4e9b5a5a9f7473f9a4ed6e2d441f2d1c32ede8b27ab"
    )
    run = OUT / "source"
    run.mkdir(parents=True)
    (run / "checkpoint").symlink_to(SOURCE / "checkpoint", target_is_directory=True)
    ds = read(SOURCE / "decision-state.json")
    evidence = dict(
        coverage=dict(
            reason="prespecified historical two-package checkpoint",
            issue=row["public_problem"],
            requirement_sources=row["requirements"],
        ),
        project_relations=ds["project_relations"],
    )
    save(run / "eligibility.json", evidence)
    save(
        ART / "protocol.json",
        dict(
            version=V,
            task=row,
            source=str(SOURCE.relative_to(ROOT)),
            checkpoint_identity=manifest["identity"],
            prefix_tokens=manifest["prefix_tokens"],
            cash_cap=read(panel.ART / "protocol.json")["cap"],
            team_token_limit=cash.LIMIT,
            incremental_token_limit_each=cash.LIMIT - manifest["prefix_tokens"],
            arms=ARMS,
            code={
                str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest()
                for p in (
                    Path(__file__),
                    Path(policy.__file__),
                    Path(repair.first.__file__),
                    ROOT / "tools/score_project_relations_v222.py",
                )
            },
            selection="Index 0 of the four archived v222 cases, before inspecting the v260 model choices; no replacement or conditioning on CHANGE.",
            shared="Restore both real sessions and workspaces. Fixed two workers. Same versioned public graph and scoped evidence, same observer, issue, budget, model, T1 context, tools and current fair-delivery notice. Empty current controller registry at historical boundary; physical copies only. Only treatment is extra menu alternatives. Prefix charged once historically, included logically in each arm.",
            endpoints="Official code and legal delivered candidate (same pinned SWE-bench scorer as the v222 source). Worker actions, adoption, ownership and selected menu are separate measurements. One development pair is descriptive.",
            max_provider_payment_basis="Existing cumulative ledger. Both arms reserved together before provider usage. No model resampling.",
        ),
    )


class ForkObserver(policy.Observer):
    def resume(self, facts):
        for member in self.rt.members:
            self.rt.policies[member].conversation.send_message(
                "The experiment resumes from this shared checkpoint with two active workers. "
                + NOTICE
            )
        return facts


def branch(arm):
    p = read(ART / "protocol.json")
    row = p["task"]
    for path, value in p["code"].items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == value
    first = repair.first
    observer = ForkObserver(OUT / "source/checkpoint", "coverage", 5)

    def restore(prepared, path):
        result = first.restore_world(prepared, path)
        w = prepared.world
        with w.store.lock():
            w.state = w.store.load()
            sw = w._software()
            assert "membership_v247" not in sw and sorted(w.live_members()) == list(policy.POOL[:2])
            sw["membership_v247"] = dict(roles={}, paused=[], priority=[], receipts={}, version=0)
            w.store.save(w.state)
        return result

    def menu(w, rt, evidence, condition):
        s = policy.public_state(w, rt, evidence, condition)
        if arm == "existing":
            s = policy.ordinary_state(s)
        return s

    adapter = SimpleNamespace(
        public_state=menu, snapshot=policy.snapshot, wire=policy.wire, apply=policy.apply
    )
    meter = cash.Meter(row, arm, p["incremental_token_limit_each"], version=V, cap=p["cash_cap"])
    module = SimpleNamespace(
        **{
            **vars(first.M),
            "Actor": repair.Actor,
            "substrate": SimpleNamespace(
                **{**vars(first.M.substrate), "prepare_case": repair.prepare_case}
            ),
        }
    )
    generate = clone_function(
        first.generate,
        {
            **vars(first),
            "M": module,
            "restore_world": restore,
            "patch": adapter,
            "Execution": DeliveryReadyExecution,
            "slot": lambda i, a: meter.slot,
        },
    )
    out = OUT / arm / "episode"
    generate(
        dict(index=row["index"], initial=2),
        "O-FIXED",
        out,
        fresh_task=row,
        shared_meter=meter,
        paired=observer,
    )


def execute():
    p = read(ART / "protocol.json")
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "dispatch.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((OUT / a / "episode").exists() for a in ARMS):
            raise ValueError("This pair has already been dispatched")
        if not cash.admit_block(p["task"]["instance_id"], arms=2, version=V, cap=p["cash_cap"]):
            raise RuntimeError("No complete block reservation")

        def invoke(arm):
            dest = OUT / arm
            dest.mkdir(exist_ok=True)
            with (dest / "launch.log").open("wb") as log:
                proc = subprocess.run([*cash.LOADER, __file__, arm], stdout=log, stderr=log)
            result = dest / "episode/result.json"
            return (
                read(result)
                if result.is_file()
                else {"status": "technical_unknown", "returncode": proc.returncode}
            )

        try:
            with ThreadPoolExecutor(2) as pool:
                results = dict(zip(ARMS, pool.map(invoke, ARMS)))
        finally:
            with cash.db() as db:
                db.execute(
                    "update calls set status='released',amount=0 where id=? and status='block_hold'",
                    (cash.hold(p["task"]["instance_id"], V),),
                )

        def score(job):
            arm, kind = job
            dest = OUT / arm / ("score-" + kind)
            proc = subprocess.run(
                [
                    *cash.LOADER,
                    ROOT / "tools/score_project_relations_v222.py",
                    "--output",
                    dest,
                    "--index",
                    "0",
                    "--kind",
                    kind,
                    "--episode",
                    OUT / arm / "episode",
                ],
                capture_output=True,
            )
            return (
                read(dest / "receipt.json")
                if (dest / "receipt.json").is_file()
                else dict(status="technical_unknown", returncode=proc.returncode)
            )

        jobs = [
            (a, k)
            for a, r in results.items()
            if r["status"] == "closed"
            for k in ("code", "delivery")
        ]
        with ThreadPoolExecutor(2) as pool:
            scores = dict(zip(jobs, pool.map(score, jobs)))
        with cash.db() as db:
            charges = db.execute(
                "select method,status,count(*),sum(tokens),sum(amount) from calls where method like ? group by method,status",
                (V + "/%",),
            ).fetchall()
        rows = {}
        for a, r in results.items():
            ep = OUT / a / "episode"
            selections = []
            for path in sorted((ep / "decisions").glob("*/state.json")):
                sp, proposal = read(path), path.with_name("proposal.json")
                choice = read(proposal).get("choice") if proposal.exists() else None
                selections.append(
                    dict(
                        step=int(path.parent.name),
                        offered=[c["family"] for c in sp["candidates"].values() if c.get("family")],
                        choice=choice,
                        selected_family=sp["candidates"].get(choice, {}).get("family"),
                    )
                )
            fork = ep / "fork.json"
            rows[a] = dict(
                result={
                    k: r[k]
                    for k in (
                        "status",
                        "error",
                        "cleanup_errors",
                        "termination",
                        "logical_tokens",
                        "osa_tokens",
                        "started",
                        "finished",
                    )
                    if k in r
                },
                fork=read(fork)["proof"] if fork.is_file() else None,
                selections=selections,
                scores={
                    k: {
                        key: val
                        for key, val in scores[a, k].items()
                        if key
                        in (
                            "status",
                            "resolved",
                            "error",
                            "cleanup_errors",
                            "run_id",
                            "candidate_tree_sha256",
                        )
                    }
                    for ar, k in jobs
                    if ar == a
                },
            )
        save(ART / "outcomes.json", dict(rows=rows, charges=charges))
        print({a: r["result"] for a, r in rows.items()}, flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "freeze":
        register()
    elif cmd == "run":
        execute()
    elif cmd in ARMS:
        branch(cmd)
    else:
        raise SystemExit("Choose freeze or run")
