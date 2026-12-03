"""Fresh K/I/D/ID runs with one frozen opening per task and asynchronous official grading."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from prepare_initial_panel_v266 import ART, GEN, ROOT, VERSION, read, save, digest
from initial_budget_v266 import CAP, TEAM, Meter, db, usage
from grade_initial_panel_v266 import grade
import run_managed_coding as managed
import run_osa_panel25_v265 as previous
from run_offline_scorer_v096 import launch_spec
from proworksim import (
    software_initial_organization_v266 as initial,
    software_opening_workers_v266 as workers,
)
from proworksim.software_fixed_organization_clone_v131 import clone_function

ARMS = ("K", "I", "D", "ID")


def freeze():
    if (ART / "factorial-protocol.json").exists():
        raise ValueError("Protocol already sealed")
    admission = read(ART / "scoring-controls.json")
    assert admission["closed"] and len(admission["selected"]) <= 8
    rows = {r["instance_id"]: r for r in read(ART / "intake.json")["rows"]}
    tasks = []
    for iid in admission["selected"]:
        ref = read(ART / "bound-plans" / (iid + ".json"))
        assert ref["status"] == "compiled" and ref["organization_hash"] == digest(ref["planned"])
        review = read(ART / "reviews" / (iid + ".json"))
        assert review["status"] == "eligible"
        credit = usage(iid, "PLAN")["settled"]["tokens"]
        assert credit == ref["planning_usage"]["settled"]["tokens"]
        tasks.append(
            dict(
                **rows[iid],
                project_hash=ref["project_hash"],
                default_hash=digest(ref["default"]),
                planned_hash=ref["organization_hash"],
                planning_tokens=credit,
            )
        )
    files = [
        Path(__file__),
        Path(previous.__file__),
        Path(managed.__file__),
        HERE / "grade_initial_panel_v266.py",
        HERE / "score_verified25.py",
        HERE / "initial_budget_v266.py",
        HERE / "prepare_initial_panel_v266.py",
        Path(initial.__file__),
        Path(workers.__file__),
        ROOT / "tools/run_dynamic_panel_v248.py",
        ROOT / "src/proworksim/software_osa_decision_v264.py",
        ROOT / "src/proworksim/software_osa_events_v264.py",
        ROOT / "src/proworksim/software_organization_patch_v262.py",
        ART / "bound-review-results.json",
        ART / "scoring-controls.json",
        ART / "worker-controls.json",
    ]
    assert read(ART / "worker-controls.json")["passed"]
    save(
        ART / "factorial-protocol.json",
        dict(
            version=VERSION,
            rows=tasks,
            primary="correct legal delivery",
            arms=ARMS,
            model="deepseek-flash",
            thinking=False,
            context="T1",
            team_token_limit=TEAM,
            total_budget_nanoyuan=CAP,
            conditions={
                "K": "default / fixed",
                "I": "OSA opening / fixed",
                "D": "default / repeated event-based OSA",
                "ID": "same OSA opening as I / same event-based OSA as D",
            },
            roster="Two actual workers in all arms. Record hypothetical staffing; no third worker charged or authorized.",
            cost="Original planner draft and repair charged once in cash and debited from each I/ID team allowance. Review overhead paid from the common account. Generation is subject to the common cash ceiling on each physical request.",
            retention="All enrolled tasks, including quiet tasks and incomplete attempts, remain in the planned paired denominator. Never resample a paid solver attempt.",
            concurrency=dict(generation=32, bootstraps=8, grading=4),
            code={str(f.relative_to(ROOT)): sha256(f.read_bytes()).hexdigest() for f in files},
        ),
    )


def worker(row, arm, *, control_root=None):
    iid = row["instance_id"]
    base = (control_root or GEN) / arm / iid
    base.mkdir(parents=True, exist_ok=True)
    rec = base / "generation-status.json"
    with (base / "generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if rec.exists():
            return
        use_plan = arm in ("I", "ID")
        book = read(ART / "bound-plans" / (iid + ".json"))
        bound = book["planned" if use_plan else "default"]
        packet = read(ART / "inputs" / (iid + ".json"))
        if (
            digest(packet) != row["project_hash"]
            or digest(bound) != row["planned_hash" if use_plan else "default_hash"]
        ):
            raise ValueError("Opening or public input changed")
        credit = row["planning_tokens"] if use_plan else 0
        limit = TEAM - credit
        meter = Meter(row, arm, limit)
        if control_root is not None:

            def block_dispatch(slot, rid, upper):
                meter.admit(slot, limit)
                save(
                    base / "dispatch-control.json",
                    dict(upper=upper, logical_team_limit=limit, provider_calls=0),
                )
                raise RuntimeError("v266 control before first provider dispatch")

            meter.reserve = block_dispatch

        class Observer(managed.Observer):
            def attach(self, w, rt, task, out, signals, public_task):
                super().attach(w, rt, task, out, signals, public_task)
                w.freeze_worker_graph()
                receipt = initial.activate(w, rt, packet, bound["graph"], digest(packet))
                self.out = out
                body = (
                    initial.worker_brief(packet, bound["graph"])
                    + "\nWithin-package public references: "
                    + json.dumps(bound["within_package_evidence"], separators=(",", ":"))
                )
                for m in rt.labels:
                    rt.policies[m].conversation.send_message(body)
                save(
                    out / "opening.json",
                    dict(
                        arm=arm,
                        logical_planning_tokens=credit,
                        worker_allocation=limit,
                        project_hash=digest(packet),
                        bound_hash=digest(bound),
                        worker_message_hash=sha256(body.encode()).hexdigest(),
                        **receipt,
                    ),
                )

        first = managed.runtime.first
        runtime = SimpleNamespace(
            **{**vars(managed.runtime), "first": SimpleNamespace(**{**vars(first), "LIMIT": limit})}
        )
        workflow = SimpleNamespace(**{**vars(managed.archived_workflow), "Execution": workers.Execution})
        generate = clone_function(
            managed.generate, {**vars(managed), "runtime": runtime, "workflow": workflow,
                               "policy": managed.archived_policy}
        )
        for attempt in (1, 2):
            ep = base / ("episode" if attempt == 1 else "recovered-setup/episode")
            raw = ep / "result.json"
            if not ep.exists():
                generate(
                    row,
                    ep,
                    meter,
                    mode="O2" if arm in ("D", "ID") else "K",
                    dynamic=False,
                    observer_type=Observer,
                )
            result = (
                read(raw)
                if raw.exists()
                else dict(status="technical_unknown", error="No terminal episode receipt")
            )
            bills = usage(iid, arm)
            if (
                control_root is not None
                or result["status"] == "closed"
                or bills.get("settled")
                or bills.get("pending")
            ):
                break
            cleanup = ep / "actor/cleanup.json"
            if not cleanup.is_file() or not read(cleanup).get("owned_actor_removed"):
                break
        if result["status"] == "closed" and (
            result["logical_tokens"] != bills.get("settled", {}).get("tokens", 0)
            or result["logical_tokens"] + credit > TEAM
        ):
            raise ValueError("Full logical token cost does not match the physical ledger")
        save(
            rec,
            dict(
                task=iid,
                arm=arm,
                episode=str(ep.relative_to(ROOT)),
                attempt=attempt,
                status=result["status"],
                termination=result.get("termination"),
                error=result.get("error"),
                started=result.get("started"),
                finished=result.get("finished"),
                planning_tokens=credit,
                generation_tokens=result.get("logical_tokens"),
                logical_tokens=result["logical_tokens"] + credit
                if result.get("logical_tokens") is not None
                else None,
                usage=bills,
            ),
        )


def assess(row, arm):
    iid = row["instance_id"]
    base = GEN / arm / iid
    rec = base / "endpoints.json"
    with (base / "grade.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if rec.is_file() and all(type(x["resolved"]) is bool for x in read(rec).values()):
            return
        gen = read(base / "generation-status.json")
        if gen["status"] != "closed":
            return
        project = clone_function(
            previous.predictions, {**vars(previous), "GEN": GEN, "METHOD": arm}
        )
        ids = project(iid, base, gen)
        endpoints = {}
        for name, label in [("code", arm), ("delivery", arm + "-delivery")]:
            ident = ids[name]
            if ident["tree"] is None:
                out = dict(status="no_legal_delivery", resolved=False)
            elif ident["empty"]:
                out = dict(status="empty_candidate", resolved=False)
            elif (
                name == "delivery"
                and ident["tree"] == ids["code"]["tree"]
                and ident["patch"] == ids["code"]["patch"]
                and type(endpoints["code"]["resolved"]) is bool
            ):
                out = dict(status="identical_locked_code", resolved=endpoints["code"]["resolved"])
            else:
                out = grade(iid, label)
                out["status"] = (
                    "official_report" if type(out["resolved"]) is bool else "technical_unknown"
                )
            endpoints[name] = dict(**ident, **out)
        save(rec, endpoints)


def invoke(action, row, arm):
    dest = GEN / arm / row["instance_id"]
    dest.mkdir(parents=True, exist_ok=True)
    cmd, env = launch_spec([str(Path(__file__).resolve()), action, row["instance_id"], arm])
    env["TMPDIR"] = str(GEN / "scratch")
    with (dest / (action + ".log")).open("ab") as out:
        return subprocess.run(cmd, env=env, stdout=out, stderr=out, check=False).returncode


def run(protocol):
    pending = [(r, a) for r in protocol["rows"] for a in ARMS]
    active = {}
    scoring = {}
    unknown = {}
    peaks = dict(generation=0, scoring=0)
    sample = previous.cpu_sample()
    time.sleep(0.4)
    with (
        (GEN / "factorial.lock").open("a") as lock,
        ThreadPoolExecutor(32) as pool,
        ThreadPoolExecutor(4) as graders,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while pending or active or scoring:
            sample, host = previous.resources(sample)
            with db() as c:
                first = {(t, a) for t, a in c.execute("SELECT DISTINCT task,arm FROM calls")}
                money = {
                    s: dict(calls=n, tokens=t, nanoyuan=v)
                    for s, n, t, v in c.execute(
                        "SELECT status,count(*),sum(tokens),sum(amount) FROM calls GROUP BY status"
                    )
                }
            warming = sum((r["instance_id"], a) not in first for r, a in active.values())
            while pending and host["can_start"] and len(active) < 32 and warming < 8:
                row, arm = pending.pop(0)
                active[pool.submit(invoke, "worker", row, arm)] = (row, arm)
                warming += int((row["instance_id"], arm) not in first)
            for futures, stage in ((active, "generation"), (scoring, "grading")):
                for future, (row, arm) in list(futures.items()):
                    if not future.done():
                        continue
                    del futures[future]
                    iid = row["instance_id"]
                    base = GEN / arm / iid
                    try:
                        rc = future.result()
                    except Exception as exc:
                        rc = repr(exc)
                    if (
                        stage == "generation"
                        and (base / "generation-status.json").is_file()
                        and read(base / "generation-status.json")["status"] == "closed"
                    ):
                        scoring[graders.submit(invoke, "grade", row, arm)] = (row, arm)
                    elif (
                        stage == "generation"
                        or not (base / "endpoints.json").is_file()
                        or any(
                            v["resolved"] is None for v in read(base / "endpoints.json").values()
                        )
                    ):
                        unknown[f"{iid}/{arm}"] = dict(stage=stage, exit=rc)
            peaks["generation"] = max(peaks["generation"], len(active))
            peaks["scoring"] = max(peaks["scoring"], min(4, len(scoring)))
            save(
                GEN / "progress.json",
                dict(
                    time=time.time(),
                    waiting=len(pending),
                    generating=[(r["instance_id"], a) for r, a in active.values()],
                    grading=len(scoring),
                    peaks=peaks,
                    ledger=money,
                    exceptions=unknown,
                ),
            )
            if active or scoring:
                wait([*active, *scoring], timeout=4, return_when=FIRST_COMPLETED)
            elif pending:
                time.sleep(4)
        save(ART / "queue-closed.json", dict(time=time.time(), peaks=peaks, exceptions=unknown))
        print("Closed", len(protocol["rows"]), "four-arm blocks", unknown, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    else:
        protocol = read(ART / "factorial-protocol.json")
        assert all(
            sha256((ROOT / f).read_bytes()).hexdigest() == h for f, h in protocol["code"].items()
        )
        if sys.argv[1] == "run":
            run(protocol)
        else:
            act, iid, arm = sys.argv[1:]
            assert arm in ARMS and act in ("worker", "grade")
            row = next(r for r in protocol["rows"] if r["instance_id"] == iid)
            (worker if act == "worker" else assess)(row, arm)
