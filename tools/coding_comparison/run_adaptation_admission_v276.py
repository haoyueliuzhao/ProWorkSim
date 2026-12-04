"""Native engineering requalification on the three original business cases, without cross-task experience."""

import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, GEN, ROOT, OLD, digest, freeze, jobs, read, rel, save
import adaptation_runtime as new
import run_verification_design_v273_3 as prior
import public_example_session as examples
from close_organization_admission_v273_2 import bundle
from initial_budget_v266 import Meter, usage
from run_offline_scorer_v096 import launch_spec
from proworksim.software_fixed_organization_clone_v131 import clone_function

DEST = ART / "engineering"
BASE = GEN / "engineering"
PLAN = DEST / "protocol.json"
TEAM = 3_000_000


def design():
    if PLAN.exists():
        return read(PLAN)
    campaign = freeze()
    p = read(prior.PLAN)
    cases = p["cases"]
    task = prior.SYMPY
    ep = ROOT / read(OLD / "runs/case-view" / (task + ".json"))["episode"]
    lock = read(ep / "closure/terminal-code/lock.json")
    cases[task] = dict(
        cases[task],
        episode=rel(ep),
        tree=lock["tree_sha256"],
        source=lock["source_reference"],
        world_sha256=digest(ep / "prepared/world/control/state.json"),
    )
    for t, spec in cases.items():
        path = ROOT / spec["episode"]
        if t == task:
            matches = [
                q
                for q in sorted((path / "public-test-rpc").glob("*/request.json"))
                if read(q)["tree_sha256"] == spec["tree"]
                and read(q.with_name("response.json"))["execution"].get("timed_out")
                and len(read(q)["public_test_selection"].get("keywords", [])) >= 2
            ]
            if len(matches) != 1:
                raise ValueError("No unique unfinished, jointly selected final candidate group")
            spec["recovery"] = rel(matches[0])
        else:
            prev = ROOT / read(prior.ART / "runs/case-view" / (t + ".json"))["episode"]
            matches = sorted((prev / "public-test-rpc").glob("*/request.json"))
            spec["control"] = rel(matches[-1])
            spec["control_episode"] = rel(prev)
    paths = [
        Path(__file__),
        Path(new.__file__),
        new.OBSERVER,
        Path(new.retention.__file__),
        ROOT / "tools/public_test_execution_v175.py",
        ROOT / "tools/run_managed_coding.py",
        Path(examples.__file__),
    ]
    plan = dict(
        cases=cases,
        inputs={rel(f): digest(f) for f in paths},
        team_tokens=TEAM,
        command_seconds=90,
        criteria={
            "scikit": "authentic delivery of archived patch after same-content independent review",
            "pylint": "same-product differential on the zero behavior plus a working positive control, actual worker check",
            "sympy": "recover the member's complete, exact selected command on the locked v21, route its completed public leaf before/at first legal opportunity and observe a new real member action on the verified product, additional same-product verification and lawful delivery reported explicitly. Require lawful same-product delivery for release to experienced workers.",
        },
        scope="Three independent fresh private team sessions. Same 90-second public command limit in these engineering probes, separate transport margin. SymPy alone recovers the previously issued unresolved final-version multi-keyword command; exact selection is not resampled or simplified. Other past synthetic or diagnostic passes do not replace a live endpoint.",
        account=campaign["opening_account"]["ledger"],
        cash_limit=campaign["spending_ceiling"],
    )
    save(PLAN, plan)
    return plan


def replay(t, p, *, directory=None, trail=None):
    spec = p["cases"][t]
    recovery = "recovery" in spec
    req = read(ROOT / spec["recovery" if recovery else "control"])
    ep = ROOT / spec["episode" if recovery else "control_episode"]
    contents = bundle(ep, req["source_reference"], req["tree_sha256"])
    base = Path(directory) if directory else BASE / "cpu" / t
    base.mkdir(parents=True, exist_ok=True)
    receipt = base / "receipt.json"
    if receipt.exists():
        return read(receipt)
    raw, _ = new.actor_types(p["command_seconds"])
    actor = raw(spec["row"], base / "actor")
    result = dict(status="unknown", task=t)
    try:
        actor.start()
        if trail:
            actor.live_recipient = trail.live
        deadline = prior.managed.runtime.first.M.DispatchDeadline(
            soft_seconds=165, hard_seconds=210
        )
        actor.bind_deadline(deadline)
        actor.world = SimpleNamespace(
            scheduled_member=req["actor_id"], live_members=lambda: (req["actor_id"],)
        )
        reply = actor.test(
            files=contents["files"],
            entry_metadata=contents["entry_metadata"],
            request={**req, "call_index": 1, "hard_deadline_monotonic": deadline.hard_at},
        )
        full = read(
            ROOT
            / spec["recovery" if recovery else "control"].replace("/request.json", "/response.json")
        )["execution"]
        ex = reply["execution"]
        cmd = json.loads((base / "actor/case-commands.jsonl").read_text().splitlines()[-1])
        frames = [
            json.loads(line) for line in (base / "actor/case-stream.jsonl").read_text().splitlines()
        ]
        if (
            ex["input_tree_sha256"] != req["tree_sha256"]
            or ex["argv"] != full["argv"]
            or ex["hidden_evaluator"]
            or cmd["error"]
            or not frames
        ):
            raise ValueError("Unbound or missing native completed cases")
        result.update(
            status="executed",
            command=cmd,
            argv=ex["argv"],
            timed_out=ex.get("timed_out", False),
            first_observed=frames[0]["observed"],
            lead_seconds=cmd["returned"] - frames[0]["observed"],
            nodes={r["node"]: r["status"] for r in frames},
            assertions_bound=sum(r["assertion"].get("assertion_count", 0) > 0 for r in frames),
            raw=rel(base / "actor/case-stream.jsonl"),
        )
        if trail:
            trail.deliver(
                cmd,
                "automatic recovery of this member's earlier complete selection on the same version; engineering command limit 90 seconds",
            )
    except Exception as e:
        result["error"] = repr(e)[:550]
    finally:
        actor.close()
        clean = base / "actor/cleanup.json"
        result["removed"] = clean.is_file() and read(clean).get("owned_actor_removed") is True
    save(receipt, result)
    return result


def worker(t):
    p = read(PLAN)
    spec = p["cases"][t]
    out = BASE / "live" / t / "episode"
    local = out.parent
    local.mkdir(parents=True, exist_ok=True)
    with (local / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dest = DEST / "live" / (t + ".json")
        if dest.exists():
            return
        if out.exists():
            raise ValueError("Existing paid identity must be reconciled")
        if any(digest(ROOT / f) != h for f, h in p["inputs"].items()):
            raise ValueError("Frozen admission changed")
        cpu = read(DEST / "controls.json")
        if not cpu["pass"]:
            raise ValueError("Native engineering controls not ready")
        trail = new.Trail(out)
        clone = clone_function(prior.old.clone_business_world, {**vars(prior.old), "GEN": BASE})

        class Continuation(prior.managed.Observer):
            def attach(self, w, rt, row, episode, signals, public_task):
                cut = clone(w, rt, spec)
                super().attach(w, rt, row, episode, signals, public_task)
                save(
                    episode / "engineering-start.json",
                    dict(
                        task=t,
                        cut=cut,
                        source=spec["source"],
                        tree=spec["tree"],
                        fresh_sessions=True,
                    ),
                )
                for m in rt.labels:
                    rt.policies[m].conversation.send_message(prior.COMMON + spec["public_brief"])

        def start(w, rt):
            if "recovery" in spec:
                rec = replay(t, p, directory=local / "restored-public-selection", trail=trail)
                if rec["status"] != "executed":
                    raise ValueError("Prior public selection could not be restored")

        observer = new.observed(
            examples.with_feedback(Continuation, design=True, source=ROOT / spec["episode"]),
            trail,
            startup=start,
        )
        fn, _ = new.runtime_generate(trail, seconds=p["command_seconds"], team_tokens=TEAM)
        arm = "osa-v276-engineering"
        meter = Meter(
            spec["row"],
            arm,
            TEAM,
            path=ROOT / p["account"],
            cash_limit=p["cash_limit"],
            version=arm,
        )
        started = time.time()
        fn(spec["row"], out, meter, dynamic=True, mode="O2", observer_type=observer)
        r = read(out / "result.json")
        u = usage(t, arm, path=ROOT / p["account"])
        save(
            dest,
            dict(
                task=t,
                arm=arm,
                status=r["status"],
                error=r.get("error"),
                termination=r.get("termination"),
                episode=rel(out),
                usage=u,
                wall_seconds=time.time() - started,
            ),
        )


def controls():
    p = design()
    results = jobs(list(p["cases"]), lambda t: replay(t, p), workers=2)
    sg = next((r for r in results if r.get("task") == prior.SYMPY), {})
    ok = (
        all(r.get("status") == "executed" and r["removed"] for r in results)
        and sg.get("timed_out")
        and sg["lead_seconds"] > 1
        and "passed" in sg["nodes"].values()
    )
    save(DEST / "controls.json", dict(rows=results, **{"pass": bool(ok)}, model_calls=0))


def dispatch():
    if not PLAN.exists():
        raise ValueError("Freeze before launch")

    def one(t):
        cmd, env = launch_spec([str(Path(__file__).resolve()), "worker", t])
        scratch = BASE / "scratch"
        scratch.mkdir(exist_ok=True, parents=True)
        env["TMPDIR"] = str(scratch)
        with (BASE / (t + ".log")).open("ab") as log:
            return dict(
                task=t, exit=subprocess.run(cmd, env=env, stdout=log, stderr=log).returncode
            )

    save(DEST / "dispatch.json", dict(slots=jobs(list(read(PLAN)["cases"]), one, workers=3)))


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        design()
    elif sys.argv[1:] == ["control"]:
        controls()
    elif sys.argv[1:] == ["run"]:
        dispatch()
    elif sys.argv[1:2] == ["worker"]:
        worker(sys.argv[2])
