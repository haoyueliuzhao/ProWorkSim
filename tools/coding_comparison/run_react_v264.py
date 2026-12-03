"""Admit complete K/O1/O2 blocks on real, independently screened SDK checkpoints."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace
import sys, subprocess, fcntl
from hashlib import sha256

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_decision_v263 as prior
import run_managed_coding as managed
from run_offline_scorer_v096 import launch_spec
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim import (
    software_evidence_v262 as contract,
    software_organization_patch_v262 as graph,
    software_osa_decision_v264 as policy,
    software_osa_events_v264 as events,
)

ROOT, read, save, cash = prior.ROOT, prior.read, prior.save, prior.harness.cash
V = "osa-react-v264"
ART = ROOT / "artifacts" / V
OUT = cash.RUN / "generation" / V
CAP = prior.CAP
ARMS = ("K", "O1", "O2")


class TrialObserver(events.Observer):
    # Save only real, previously scarce events, before any strategy response at that cut.
    def after_event(self, prepared, rt, outcome, osa_tokens):
        ev = getattr(self, "last_qualified", None)
        if (
            not ev
            or ev["type"] not in {"dependency", "integration", "regression"}
            or self.w.protocol()["terminal"]
        ):
            return
        if rt.team_budget.snapshot()["available_tokens"] < 3 * graph.ctrl.CALL_BOUND:
            return
        from proworksim.software_sdk_resume_v203_3_4 import save as capture

        path = OUT / "new-public-sites" / self.task["instance_id"] / ev["type"]
        try:
            path.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            return
        try:
            capture(
                prepared,
                rt,
                path / "checkpoint",
                control_state={"public_event": ev, "prefix_osa_tokens": osa_tokens},
            )
            save(
                path / "eligibility.json",
                dict(
                    trigger=ev,
                    prefix_osa_tokens=osa_tokens,
                    origin=self.mode,
                    source_episode=str(self.out),
                ),
            )
        except (OSError, ValueError, RuntimeError) as error:
            save(path / "capture-error.json", dict(error=str(error)[:400]))
        return


def freeze():
    f = ART / "protocol.json"
    if f.exists():
        raise ValueError("Already registered")
    pr = read(prior.ART / "receipt-r2/protocol.json")
    res = {r["task"]: r for r in read(prior.ART / "receipt-r2/results.json")["results"]}
    slots = []
    excluded = []
    for c in pr["cases"]:
        r = res[c["task"]]
        if c["source"] != "exact_checkpoint" or r["status"] != "decision_checked":
            excluded.append(
                dict(
                    task=c["task"],
                    reason="decision packet only"
                    if c["source"] != "exact_checkpoint"
                    else r["status"],
                )
            )
            continue
        source = ROOT / c["path"]
        mf = read(source / "manifest.json")
        assert c["identity"] == mf["identity"] and mf["prefix_tokens"] == c["prefix_tokens"]
        target = OUT / c["task"] / "source"
        target.mkdir(parents=True, exist_ok=False)
        (target / "checkpoint").symlink_to(source, target_is_directory=True)
        save(target / "eligibility.json", dict(trigger=c["trigger"]))
        slots.append(
            {
                k: c[k]
                for k in (
                    "task",
                    "task_row",
                    "public_task_manifest",
                    "path",
                    "identity",
                    "prefix_tokens",
                    "trigger",
                )
            }
        )
    files = [
        Path(__file__),
        Path(managed.__file__),
        Path(contract.__file__),
        Path(graph.__file__),
        Path(policy.__file__),
        Path(events.__file__),
        ROOT / "tools/run_dynamic_panel_v248.py",
        ROOT / "tools/score_project_relations_v222.py",
    ]
    save(
        f,
        dict(
            version=V,
            cap_nanoyuan=CAP,
            arms=ARMS,
            planned_tasks=8,
            cases=slots,
            excluded=excluded,
            scope="Match all three conditions on identical initial SDK sessions and code, T1, model, tool and risk/delivery contract. K keeps its organization, O1 can decide at first qualified event, O2 at materially new events. First decision uses the identical prompt and rules, independent model samples. Normal sites start without a forced call. No C/N. Whole-block admission before dispatch; no interim score-driven replacement. Eligibility was reviewed without scores.",
            code={str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files},
        ),
    )
    print([r["task"] for r in slots], excluded, flush=True)


def branch(c, arm):
    plan = read(ART / "protocol.json")
    assert arm in ARMS and all(
        sha256((ROOT / f).read_bytes()).hexdigest() == h for f, h in plan["code"].items()
    )
    r = c["task_row"]
    limit = 5000000 - c["prefix_tokens"]
    meter = cash.Meter(r, arm, limit, version=V, cap=CAP)
    managed.generate(
        r,
        OUT / c["task"] / arm / "episode",
        meter,
        checkpoint=OUT / c["task"] / "source/checkpoint",
        mode=arm,
        observer_type=TrialObserver,
        archived_profile=True,
    )


def invoke(args, log):
    cmd, env = launch_spec([str(Path(__file__).resolve()), *args])
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as f:
        return subprocess.run(cmd, env=env, stdout=f, stderr=f).returncode


def run():
    plan = read(ART / "protocol.json")
    cases = list(plan["cases"])
    pending = cases[:]
    active = {}
    records = {}
    with (
        (OUT / "dispatch.lock").open("a") as lock,
        ThreadPoolExecutor(4) as gen,
        ThreadPoolExecutor(2) as graders,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((OUT / c["task"] / a / "episode").exists() for c in cases for a in ARMS):
            raise ValueError("Batch already dispatched")
        while pending or active:
            for c in list(pending):
                limit = 5000000 - c["prefix_tokens"]
                admit = clone_function(cash.admit_block, {**vars(cash), "LIMIT": limit})
                if not admit(c["task"], arms=3, version=V, cap=CAP):
                    continue
                pending.remove(c)
                t = c["task"]
                records[t] = {}
                for a in ARMS:
                    f = gen.submit(invoke, ["worker", t, a], OUT / t / a / "launch.log")
                    active[f] = (t, a, "generation")
            if not active:
                break
            done = next(as_completed(active))
            t, a, kind = active.pop(done)
            try:
                rc = done.result()
            except Exception as exc:
                rc = str(exc)
            root = OUT / t / a
            if kind == "generation":
                file = root / "episode/result.json"
                r = read(file) if file.exists() else {"status": "technical_unknown", "exit": rc}
                records[t][a] = {
                    k: r[k]
                    for k in (
                        "status",
                        "error",
                        "termination",
                        "logical_tokens",
                        "prefix_tokens",
                        "osa_tokens",
                        "started",
                        "finished",
                        "cleanup_errors",
                    )
                    if k in r
                }
                if r["status"] == "closed":
                    for k in ("code", "delivery"):
                        f = graders.submit(
                            invoke, ["score", t, a, k], root / ("grade-" + k + ".log")
                        )
                        active[f] = (t, a, k)
                if all(a in records[t] for a in ARMS):
                    with cash.db() as db:
                        db.execute(
                            "update calls set status='released',amount=0 where id=? and status='block_hold'",
                            (cash.hold(t, V),),
                        )
            else:
                fp = root / ("score-" + kind) / "receipt.json"
                r = read(fp) if fp.exists() else dict(status="technical_unknown", exit=rc)
                records[t][a][kind] = {
                    k: r.get(k)
                    for k in (
                        "status",
                        "resolved",
                        "candidate_tree_sha256",
                        "error",
                        "cleanup_errors",
                    )
                }
            save(ART / "progress.json", records)
    save(ART / "outcomes.json", dict(rows=records, unstarted=[c["task"] for c in pending]))
    print(
        {
            t: {
                a: (
                    r.get("status"),
                    r.get("code", {}).get("resolved"),
                    r.get("delivery", {}).get("resolved"),
                )
                for a, r in v.items()
            }
            for t, v in records.items()
        },
        flush=True,
    )


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "freeze":
        freeze()
    elif action == "run":
        run()
    else:
        task, arm = sys.argv[2:4]
        c = next(c for c in read(ART / "protocol.json")["cases"] if c["task"] == task)
        if action == "worker":
            branch(c, arm)
        elif action == "score":
            import score_project_relations_v222 as scorer

            kind = sys.argv[4]
            scorer.main(
                SimpleNamespace(
                    index=c["task_row"]["index"],
                    kind=kind,
                    episode=OUT / task / arm / "episode",
                    output=OUT / task / arm / ("score-" + kind),
                ),
                task_row=c["task_row"],
            )
        else:
            raise SystemExit(2)
