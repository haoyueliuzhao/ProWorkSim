"""Balanced four-arm organization experiment and matched continuations with an independent cash ceiling."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_lifecycle_v301 import (
    ARMS,
    DEST,
    GEN,
    PLAN,
    ROOT,
    TEAM,
    V,
    digest,
    freeze_file,
    identity,
    invoke,
    read,
    save,
)
from run_experience25_v295 import bind
import run_organization_pilot_v294 as pilot
from proworksim import software_candidate_finish as workflow
from proworksim import software_sdk_resume_v203_3_2 as sdk
from initial_budget_v266 import db

PAIRS = ("O-Full-KEEP", "O-Full-ADAPT")


def condition(arm):
    base = arm.removesuffix("-r2")
    if base in PAIRS:
        base = "O-Full"
    if base not in ARMS:
        raise ValueError("Unregistered condition")
    return dict(
        planned_opening=base in ("O-Init", "O-Full"), dynamic=base in ("O-Dynamic", "O-Full")
    )


def task(iid):
    return next(r for r in read(PLAN)["rows"] if r["instance_id"] == iid)


def packet(row):
    pk = read(DEST / "inputs" / (row["instance_id"] + ".json"))
    if identity(pk) != row["input_sha256"] or pk["candidate_member"]["eligible"]:
        raise ValueError("Opening input changed")
    return pk


def opening(root, row, arm, pk, account, bank):
    if not condition(arm)["planned_opening"]:
        return dict(status="fixed", graph=pilot.opening.fixed(pk), tokens=0)
    return bind(pilot.opening_seed, V=V)(root, row, arm, pk, account, [])


def observer(trail, pk, seed, arm):
    dynamic = arm == "OE" or condition(arm)["dynamic"]  # the native fork reuses its parent observer
    parent = pilot.make_observer(trail, pk, seed, "O0" if dynamic else "K")

    class Lifecycle(parent):
        def before_activation(self, prepared, rt, facts, state, proposal, osa_tokens, policy):
            if (
                arm != "O-Full"
                or self.checkpoint
                or proposal.get("choice") not in state["candidates"]
            ):
                return
            cut = self.native_out / "first-eligible"
            if cut.exists():
                return
            cut.mkdir()
            try:
                # Both branches inherit the parent's decision cost, and reuse its already chosen
                # proposal. Persist the actual public state *after* charging the decision.
                after = policy.public_state(self.w, rt, facts, "O-DYNAMIC")
                selected = proposal["choice"]
                if after["candidates"].get(selected) != state["candidates"][selected]:
                    raise ValueError(
                        "Original proposal no longer executable after assessment debit"
                    )
                freeze_file(cut / "selected-proposal.json", proposal)
                freeze_file(cut / "resume-state.json", after)
                ctrl = self.checkpoint_state(facts)
                ctrl["lifecycle_observer"] = {
                    k: sdk.json_attrs(getattr(self, k)) for k in ("gate", "progress")
                }
                ctrl["lifecycle_history"] = sdk.fields(
                    self,
                    ("history", "latest", "announced", "events", "lifecycle", "assessed", "first"),
                )
                ctrl["lifecycle_world"] = sdk.fields(
                    self.w, ("coordination_candidates", "last_public_refusal")
                )
                manifest = pilot.checkpoint_save(
                    prepared, rt, cut / "checkpoint", control_state=ctrl
                )
                save(cut / "eligibility.json", dict(**facts, prefix_osa_tokens=osa_tokens))
                save(
                    cut / "boundary.json",
                    dict(
                        step=rt.opportunities,
                        state_sha256=identity(after),
                        manifest=manifest["identity"],
                        remaining_team_tokens=TEAM
                        - seed["tokens"]
                        - osa_tokens
                        - manifest["prefix_tokens"],
                    ),
                )
            except Exception as exc:
                save(
                    cut / "capture-error.json", dict(reason=repr(exc), opportunity=rt.opportunities)
                )

    return Lifecycle


def resume(parent, trail, cut):
    native = pilot.resumed_observer(parent, trail, cut)

    class Restored(native):
        def resume(self, facts):
            actual = super().resume(facts)
            ctrl = sdk.read(self.checkpoint)[0]["control_state"]
            observers = ctrl["lifecycle_observer"]
            sdk.apply(self.gate, observers["gate"])
            self.progress.restore_checkpoint(observers["progress"])
            sdk.apply(self, ctrl["lifecycle_history"])
            sdk.apply(self.w, ctrl["lifecycle_world"])
            return actual

    return Restored


def worker(iid, arm):
    p = read(PLAN)
    repeat = arm.endswith("-r2")
    if repeat and iid not in p["repetitions"]:
        raise ValueError("Unregistered repeat")
    if arm not in ARMS and arm not in PAIRS and not (repeat and arm[:-3] in ARMS):
        raise ValueError(arm)
    run = bind(
        pilot.branch,
        GEN=GEN,
        V=V,
        ARMS=(*ARMS, *(a + "-r2" for a in ARMS)),
        row_for=task,
        freeze=lambda: p,
        eligible_opening=packet,
        opening_seed=opening,
        make_observer=observer,
        resumed_observer=resume,
    )
    run(
        iid,
        arm,
        workflow_module=workflow,
        dynamic_override=condition(arm)["dynamic"],
        experience=False,
        pair_source="O-Full",
        replay_selected=arm in PAIRS,
        block_group="repeat-blocks" if repeat else "blocks",
    )


def call(cmd, iid, arm):
    from run_offline_scorer_v096 import launch_spec
    import subprocess

    command, env = launch_spec([str(Path(__file__).resolve()), cmd, iid, arm])
    logs = GEN / "logs"
    logs.mkdir(exist_ok=True)
    scratch = GEN / "scratch"
    scratch.mkdir(exist_ok=True)
    env["TMPDIR"] = str(scratch)
    with (logs / f"{cmd}-{arm}-{iid}.log").open("ab") as f:
        return subprocess.run(command, env=env, cwd=ROOT, stdout=f, stderr=f).returncode


def score(iid, arm):
    bind(pilot.score, GEN=GEN, V=V, row_for=task, invoke=call)(iid, arm)


def block(iid, arms, group, reserve, extra=None):
    p = read(PLAN)
    path = GEN / group / (iid + ".json")
    if not path.exists():
        with db(ROOT / p["ledger"]) as conn:
            paid, held = conn.execute(
                "select coalesce(sum(case when status='settled' then amount end),0), coalesce(sum(case when status='pending' then amount end),0) from calls"
            ).fetchone()
        if held or paid + reserve > p["cash_ceiling"]:
            return dict(status="not_admitted", settled=paid, held=held, required=reserve)
        freeze_file(
            path, dict(task=iid, reserved=reserve, cap=paid + reserve, arms=arms, **(extra or {}))
        )
    errors = []
    with ThreadPoolExecutor(len(arms)) as workers, ThreadPoolExecutor(2) as scorers:
        jobs = {
            workers.submit(call, "worker", iid, a): a
            for a in arms
            if not (GEN / a / iid / "started.json").exists()
        }

        def gradeable(a):
            return (GEN / a / iid / "episode/candidate-lock.json").is_file() and not (
                GEN / a / iid / "endpoints.json"
            ).is_file()

        scores = {
            scorers.submit(call, "score", iid, a): a
            for a in arms
            if a not in jobs.values() and gradeable(a)
        }
        for job in as_completed(jobs):
            a = jobs[job]
            if job.result():
                errors.append(dict(arm=a, phase="generation"))
            if gradeable(a):
                scores[scorers.submit(call, "score", iid, a)] = a
        for job in as_completed(scores):
            if job.result():
                errors.append(dict(arm=scores[job], phase="scoring"))
    return dict(status="attempted", errors=errors)


def go():
    p = read(PLAN)
    gate = read(DEST / "stage-a.json")
    if len(gate["latest_replays"]["correct_but_unsubmitted"]) != 4:
        raise ValueError("Missing historical replay")

    def admitted(iid):
        files = {
            m: GEN.parents[1] / "scores" / V / m / iid / "score.json" for m in ("gold", "empty")
        }
        while not all(f.is_file() for f in files.values()):
            if (DEST / "environment-controls.json").is_file():
                return False
            time.sleep(10)
        return read(files["gold"])["resolved"] is True and read(files["empty"])["resolved"] is False

    with (GEN / "queue.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        runs = []

        def log(group, iid, result):
            runs.append(dict(phase=group, task=iid, **result))
            save(DEST / "queue.json", runs)

        for group, items, arms in (
            ("blocks", p["pilot"], ARMS),
            ("repeat-blocks", p["repetitions"], [a + "-r2" for a in ARMS]),
        ):
            for iid in items:
                if not admitted(iid):
                    log(group, iid, dict(status="environment_not_admitted"))
                    continue
                log(group, iid, block(iid, arms, group, p["reserve_per_block"]))
        for iid in p["pilot"]:
            cut = GEN / "O-Full" / iid / "episode/first-eligible"
            if not (cut / "boundary.json").exists():
                log(
                    "pair-blocks",
                    iid,
                    dict(status="capture_error" if cut.exists() else "no_selected_site"),
                )
                continue
            b = read(cut / "boundary.json")
            log(
                "pair-blocks",
                iid,
                block(
                    iid,
                    PAIRS,
                    "pair-blocks",
                    2 * 8000 * b["remaining_team_tokens"],
                    dict(manifest=b["manifest"]),
                ),
            )
        save(GEN / "queue-ended.json", dict(time=time.time(), blocks=runs))


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "go":
        go()
    elif cmd == "worker":
        worker(*args)
    elif cmd == "score":
        score(*args)
    elif cmd == "official":
        if (
            args[1] not in ARMS
            and args[1] not in PAIRS
            and not args[1].endswith(("-r2", "-delivery"))
        ):
            raise ValueError(args)
        from score_verified25 import score as official

        if not (GEN.parents[1] / "scores" / V / args[1] / args[0] / "score.json").exists():
            official(args[0], args[1], V, V, frozen_panel=PLAN)
    else:
        raise ValueError(cmd)
