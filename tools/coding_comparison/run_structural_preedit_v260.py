"""Complete both pre-edit repository pairs in the frozen four-checkpoint development panel."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import fcntl
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_structural_pair_v260_1 as boot
from run_offline_scorer_v096 import launch_spec

base = boot.base
ROOT, read, save = base.ROOT, base.read, base.save
V = "osa-structural-preedit-v260-1"
ART = ROOT / "artifacts" / V
OUT = base.cash.RUN / "generation" / V
ARMS = base.ARMS


def register():
    if (ART / "protocol.json").exists():
        raise ValueError("Already frozen")
    parent = read(boot.ART / "protocol.json")
    rows = read(ROOT / "artifacts/software-benchmark-v222/protocol-r1/candidate-tasks.json")["rows"]
    included = []
    screen = []
    for row in rows:
        idx = row["index"]
        src = ROOT / f"runs/software-benchmark-v222/paired4-r1/task-{idx:02d}/PREFIX"
        ds = read(src / "decision-state.json")
        leaves = {k: v for k, v in ds["graph"]["work"].items() if not v["children"]}
        eligible = (
            len(leaves) == 2
            and not ds["reason_flags"]["actual_code_progress"]
            and not any(v["authors"] for v in leaves.values())
        )
        screen.append(
            dict(
                index=idx,
                task=row["instance_id"],
                authors={k: v["authors"] for k, v in leaves.items()},
                pre_edit=eligible,
            )
        )
        if not eligible:
            continue
        included.append(idx)
        proof = read(src / "checkpoint/manifest.json")
        out = OUT / row["instance_id"] / "source"
        out.mkdir(parents=True, exist_ok=False)
        (out / "checkpoint").symlink_to(src / "checkpoint", target_is_directory=True)
        save(
            out / "eligibility.json",
            dict(
                coverage=dict(
                    reason="all prespecified two-package prefixes with no code authors",
                    issue=row["public_problem"],
                    requirement_sources=row["requirements"],
                ),
                project_relations=ds["project_relations"],
            ),
        )
        plan = {
            **parent,
            "version": V,
            "task": row,
            "source": str(src.relative_to(ROOT)),
            "prefix_tokens": proof["prefix_tokens"],
            "checkpoint_identity": proof["identity"],
            "incremental_token_limit_each": base.cash.LIMIT - proof["prefix_tokens"],
            "selection": "All original four checkpoints with exactly two leaves, no recorded authors and no actual code progress. Selection uses only pre-decision facts. Supplemental after the Django pair. No replacement and no repeated model samples.",
            "bootstrap": boot.V,
        }
        plan.pop("original_bootstrap", None)
        plan["code"] = {
            **plan["code"],
            str(Path(__file__).relative_to(ROOT)): sha256(Path(__file__).read_bytes()).hexdigest(),
        }
        save(ART / row["instance_id"] / "protocol.json", plan)
    assert included == [1, 3]
    save(
        ART / "protocol.json",
        dict(
            version=V,
            screen=screen,
            plans=included,
            arms=ARMS,
            cash_cap=parent["cash_cap"],
            endpoints="Report each pair and each source tree. Same code/correct-delivery and usage endpoints as Django. No pool with the 16 archived choice probes. Two simultaneous pairs at most, two official scores at most.",
            prior_result_for_scope="The Django branches delivered the already present prefix source. Both remaining pre-edit sites were chosen so that a correct repair must be produced during the continuation.",
        ),
    )


def child(task, arm):
    directory = ART / task
    if (
        task not in {r["task"] for r in read(ART / "protocol.json")["screen"] if r["pre_edit"]}
        or arm not in ARMS
    ):
        raise ValueError("Unregistered branch")
    base.clone_function(base.branch, {**boot.common, "V": V, "ART": directory, "OUT": OUT / task})(
        arm
    )


def invoke(script, args):
    cmd, env = launch_spec([str(script), *(str(arg) for arg in args)])
    return cmd, env


def run():
    reg = read(ART / "protocol.json")
    tasks = [r["task"] for r in reg["screen"] if r["pre_edit"]]
    slots = [(t, a) for t in tasks for a in ARMS]

    def generate(slot):
        task, arm = slot
        dst = OUT / task / arm
        dst.mkdir(exist_ok=False)
        cmd, env = invoke(__file__, [task, arm])
        with (dst / "launch.log").open("wb") as log:
            result = subprocess.run(cmd, env=env, stdout=log, stderr=log)
        file = dst / "episode/result.json"
        return (
            read(file)
            if file.exists()
            else dict(status="technical_unknown", returncode=result.returncode)
        )

    def score(job):
        task, arm, kind = job
        plan = read(ART / task / "protocol.json")
        target = OUT / task / arm
        score_dir = target / ("score-" + kind)
        cmd, env = invoke(
            ROOT / "tools/score_project_relations_v222.py",
            [
                "--output",
                score_dir,
                "--index",
                plan["task"]["index"],
                "--kind",
                kind,
                "--episode",
                target / "episode",
            ],
        )
        proc = subprocess.run(cmd, env=env, capture_output=True)
        return (
            read(score_dir / "receipt.json")
            if (score_dir / "receipt.json").exists()
            else dict(status="technical_unknown", returncode=proc.returncode)
        )

    with (OUT / "dispatch.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((OUT / t / a).exists() for t, a in slots):
            raise ValueError("This batch already started")
        held = []
        results = {}
        grades = {}
        try:
            for t in tasks:
                if not base.cash.admit_block(t, arms=2, version=V, cap=reg["cash_cap"]):
                    raise RuntimeError("Complete pair reservation unavailable")
                held.append(t)
            from concurrent.futures import as_completed

            with ThreadPoolExecutor(4) as generators, ThreadPoolExecutor(2) as graders:
                futures = {generators.submit(generate, s): s for s in slots}
                scoring = {}
                for future in as_completed(futures):
                    t, a = futures[future]
                    try:
                        r = future.result()
                    except Exception as exc:
                        r = dict(status="technical_unknown", error=str(exc))
                    results[t, a] = r
                    if r["status"] == "closed":
                        for k in ("code", "delivery"):
                            job = (t, a, k)
                            scoring[graders.submit(score, job)] = job
                for future, job in scoring.items():
                    try:
                        grades[job] = future.result()
                    except Exception as exc:
                        grades[job] = dict(status="technical_unknown", error=str(exc))
        finally:
            with base.cash.db() as db:
                for t in held:
                    db.execute(
                        "update calls set status='released',amount=0 where id=? and status='block_hold'",
                        (base.cash.hold(t, V),),
                    )
        for t in tasks:
            with base.cash.db() as db:
                charges = db.execute(
                    "select method,status,count(*),sum(tokens),sum(amount) from calls where method like ? and task=? group by method,status",
                    (V + "/%", t),
                ).fetchall()
            rows = {}
            for a in ARMS:
                r = results[t, a]
                rows[a] = dict(
                    result={
                        k: r[k]
                        for k in (
                            "status",
                            "error",
                            "logical_tokens",
                            "osa_tokens",
                            "termination",
                            "started",
                            "finished",
                            "cleanup_errors",
                        )
                        if k in r
                    },
                    scores={
                        k: {
                            f: v
                            for f, v in grades[t, a, k].items()
                            if f
                            in (
                                "status",
                                "resolved",
                                "run_id",
                                "candidate_tree_sha256",
                                "cleanup_errors",
                                "error",
                            )
                        }
                        for k in ("code", "delivery")
                        if (t, a, k) in grades
                    },
                )
            save(ART / t / "outcomes.json", dict(rows=rows, charges=charges))
        print("Pre-edit pairs closed", tasks, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        register()
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        child(*sys.argv[1:])
