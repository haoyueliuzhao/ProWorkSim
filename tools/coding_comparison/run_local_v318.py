"""Local BF16 calibration. Each actor runs inside a fresh SDK process."""

import sys
import os
import fcntl
import time
import json
import traceback
import shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from types import SimpleNamespace
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local

if __name__ == "__main__" and sys.argv[1] in ("worker", "probe"):
    local.configure(local.role_model(sys.argv[3], "worker"))
import run_team_v315 as b
import score_windows_v314 as scorer

if local.VERSION == "local-v321":
    from proworksim import software_team_v321 as team
else:
    from proworksim import software_team_v316 as team
from run_team_v315 import old, TASKS

V = "osa-" + local.VERSION
GEN = b.GEN.with_name(V)
ART = local.ROOT / "artifacts" / local.VERSION
PLAN = ART / "protocol.json"
ROWS = {x["instance_id"]: x for x in b.SOURCE["rows"]}
TEAM = 5000000
STAGES = [("G-S", "Q-S"), ("G-K", "Q-K"), ("G-G", "Q-Q"), ("Q-G", "G-Q")]
if local.VERSION == "local-v321":
    STAGES = STAGES[2:]
entry = Path(__file__).with_name("run_" + local.VERSION.replace("-", "_") + ".py")
invoke = old.bind(b.prev.batch.invoke, __file__=str(entry), GEN=GEN)
grade = old.bind(b.prev.batch.grade, GEN=GEN, invoke=invoke)
score = old.bind(
    scorer.run,
    TASKS=TASKS,
    V=V,
    GEN=GEN,
    PLAN=PLAN,
    ROWS=ROWS,
    invoke=invoke,
    ARMS=[g for pair in STAGES for g in pair],
)


def protocol():
    controls = old.read(
        b.BASE
        / (
            "qualified-controls.json"
            if local.VERSION in ("local-v326", "local-v326r1")
            else "controls.json"
        )
    )
    if {(x["task"], x["control"], x["result"]["resolved"]) for x in controls} != {
        (i, c, c == "gold") for i in TASKS for c in ("gold", "empty")
    }:
        raise ValueError("Environment control mismatch")
    return dict(
        single_agent="OpenHands-Single",
        shared_endpoint="official_code",
        project_delivery="managed arms only",
        version=V,
        rows=list(ROWS.values()),
        pilot=TASKS,
        stages=[list(x) for x in STAGES],
        models={k: dict(repo=v["repo"], revision=v["revision"]) for k, v in local.MODELS.items()},
        model_manifest=old.digest(local.ROOT / "artifacts/local-v318/models.json"),
        controls=old.digest(b.BASE / "controls.json"),
        sources={
            p.name: old.digest(p)
            for p in [
                Path(__file__),
                Path(local.__file__),
                Path(team.__file__),
                Path(team.mid.__file__),
                Path(b.__file__),
                Path(__file__).with_name("serve_local_v318.py"),
                *(Path(__file__).with_name(name+".py") for name in (
                    "native_single","run_verified25","verified25_worker","verified25_evidence","score_windows_v314")),
                *(local.ROOT/"src/proworksim"/(name+".py") for name in (
                    "software_worker_feedback","format_diagnostics","software_team_v322")),
            ]
        },
        routes={k: list(local.ROUTES[k]) for pair in STAGES for k in pair},
        team_tokens=TEAM,
        context=local.WINDOW,
        max_output=local.OUTPUT,
        mode="BF16 non-thinking",
        seed=local.SEED,
        temperature=1,
        top_p=1,
        design="Same Verified development tasks from original tree. No experience. Share each OSA opening across worker models. Debit once per team, count physical use separately. No remote inference.",
    )


def setup():
    p = protocol()
    if PLAN.exists() and old.read(PLAN) != p:
        raise RuntimeError("Frozen deployment changed")
    if not PLAN.exists():
        old.freeze_file(PLAN, p)
    for dest in [GEN, GEN.parents[1] / "scores" / V]:
        target = local.WORK / dest.parent.name
        target.mkdir(exist_ok=True)
        if not dest.is_symlink():
            dest.symlink_to(target, target_is_directory=True)
        if dest.resolve() != target:
            raise ValueError(dest)
    (GEN / "logs").mkdir(exist_ok=True)


def opening(row, pk, group):
    key = local.ROUTES[group][0]
    iid = row["instance_id"]
    if local.VERSION in ("local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5"):
        path = local.ROOT / "runs/local-v330r2/generation/openings" / key / iid / "seed.json"
        if group != "Q-D" or old.digest(path) != old.read(PLAN)["inherited"][iid]["sha256"]:
            raise ValueError("Frozen opening changed")
        return old.read(path)
    d = GEN / "openings" / key / iid
    d.mkdir(parents=True, exist_ok=True)
    with (d / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rec = d / "seed.json"
        if rec.exists():
            seed = old.read(rec)
            if seed["input_hash"] != old.identity(pk) or seed["model"] != key:
                raise ValueError("Opening mismatch")
            return seed
        if group == "Q-D" and local.VERSION in ("local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5"):
            raise ValueError("v331 requires the matching v330 opening")
        (d / "started").touch(exist_ok=False)
        wire = b.start_wire(pk)
        meter = local.Meter(row, group, 100000, d)
        graph = b.r.base.graph(pk)
        errors = []
        for _ in range(2):
            response = meter.call(
                wire, "opening", "osa", d / "requests", local.estimate(key, wire) + 64
            )
            try:
                (call,) = response["choices"][0]["message"].get("tool_calls") or []
                if call["function"]["name"] != "activate_organization":
                    raise ValueError("Wrong tool")
                selection = b.r.ORG._strict_json(call["function"]["arguments"])
                builder=team.construct if local.VERSION in ("local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5") else b.ctx.construct
                graph=builder(pk,deepcopy(graph),selection)
                break
            except (KeyError, ValueError, TypeError, IndexError, b.r.ORG.ValidationError) as err:
                errors.append(str(err)[:220])
                wire["messages"].append(
                    dict(
                        role="user",
                        content="Return a complete valid choice via the tool. " + errors[-1],
                    )
                )
        else:
            selection = None
        seed = dict(
            model=key,
            graph=graph,
            status=["valid", "repaired", "fallback"][len(errors)],
            errors=errors,
            selection=selection,
            tokens=meter.tokens,
            input_hash=old.identity(pk),
        )
        old.freeze_file(rec, seed)
        return seed


def generate(iid, group):
    row = ROWS[iid]
    arm = "I" if group == "Q-I" else group[-1] if group[-1] in "SK" else "D"
    treatment = "C"
    if local.VERSION in ("local-v326", "local-v326r1"):
        if group not in {"Q-A", "Q-B", "Q-C", "Q-D"}:
            raise ValueError("Unknown fixed pair arm")
        arm, treatment = "K", group[-1]
    if local.VERSION in ("local-v327", "local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5") and arm != "S":
        treatment = "B"
    root = GEN / group / iid
    if arm == "S":
        from native_single import generate as generate_native
        return generate_native(local,row,group,V,root,TEAM,b.packet(row)["issue"])
    root.mkdir(parents=True, exist_ok=False)
    ep = root / "episode"
    local.dump(root / "started.json", dict(time=time.time(), group=group, task=iid))
    status = dict(
        instance_id=iid,
        condition=group,
        status="technical_unknown",
        episode=str(ep.relative_to(local.ROOT)),
    )
    try:
        spec = b.scope(iid)
        pk = b.packet(row)
        seed = (
            opening(row, pk, group)
            if arm in ("I", "D")
            else b.opening(root, row, arm, pk, None, [])
        )
        local.dump(root / "opening.json", seed)
        limit = TEAM - seed["tokens"]
        strategy = team.Strategy(arm == "D")
        layer = local.runtime(b, strategy, spec, group)
        strategy.solo = False
        if local.VERSION in ("local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5"):
            strategy.public=dict(issue=pk["issue"],obligations=pk["obligations"],behaviors=spec)
        stack = team.workflow(strategy, spec, treatment, TEAM)
        stack.organization_id = "FREE2"
        trail = b.r.pilot.VersionTrail(ep)
        trail.ada_candidates = []
        fn, _ = layer.stream.runtime_generate(trail, team_tokens=limit)
        policy = fn.__globals__["policy"]

        def assess(state, ask):
            previous_finish = None

            def send(wire, phase):
                nonlocal previous_finish
                outgoing = deepcopy(wire)
                if local.VERSION in ("local-v330r2","local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5"):
                    outgoing["max_tokens"] = team.policy.retry_tokens(phase, previous_finish)
                elif local.VERSION in ("local-v327", "local-v330"):
                    outgoing["max_tokens"] = 4096
                body = json.loads(outgoing["messages"][-1]["content"])
                body["public_anomaly_candidates"] = trail.ada_candidates[-3:]
                outgoing["messages"][-1]["content"] = json.dumps(
                    body, ensure_ascii=False, separators=(",", ":")
                )
                name = phase.removesuffix("_repair")
                tool = outgoing["tools"][0]["function"]
                if name != "organization" or tool["name"] != name:
                    raise ValueError("Unexpected OSA phase")
                tool["name"] = "activate_organization"
                answer = deepcopy(ask(outgoing, phase))
                previous_finish = answer["choices"][0].get("finish_reason")
                for call in answer["choices"][0]["message"].get("tool_calls") or []:
                    function = call["function"]
                    function["name"] = (
                        name if function["name"] == "activate_organization" else "invalid_function"
                    )
                return answer

            return policy.assess(state, send)

        options = {**vars(policy), "assess": assess}
        if hasattr(team, "finalize_decision"):
            options.update(
                finalize_decision=team.finalize_decision,
                public_state=lambda *args: team.project_state(policy.public_state(*args)),
            )
        run = old.bind(fn, workflow=stack, policy=SimpleNamespace(**options))

        class GroupDirectory:
            def __truediv__(self, branch):
                if branch != arm:
                    raise ValueError(branch)
                return GEN / group

        base = GroupDirectory()
        observer = old.bind(
            b.observer, GEN=base, multi_observer=old.bind(b.multi_observer, GEN=base)
        )
        observer_type = observer(trail, pk, seed, arm)
        if local.VERSION == "local-v327" and arm == "D":
            from run_local_v327 import capture

            observer_type = capture(observer_type, trail, seed, limit, old)
        meter = local.Meter(row, group, limit, root)
        run(
            row,
            ep,
            meter,
            dynamic=arm == "D",
            mode="O2" if arm == "D" else "K",
            observer_type=observer_type,
        )
        end = old.read(ep / "result.json")
        status.update(
            logical_tokens=seed["tokens"] + meter.tokens,
            opening_tokens=seed["tokens"],
            inherited_tokens=seed["tokens"] if local.VERSION in ("local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5") else 0,
            termination=end.get("termination"),
            error=end.get("error"),
        )
        if end.get("cleanup_errors") or (
            end["status"] == "closed" and end["logical_tokens"] != meter.tokens
        ):
            raise RuntimeError("Cleanup or token receipt mismatch")
        status["status"] = end["status"]
    except Exception as exc:
        status.update(error=repr(exc), traceback=traceback.format_exc())
    local.dump(root / "generation-status.json", dict(**status, finished=time.time()))
    print(status, flush=True)


def runone(iid, group):
    folder = GEN / group / iid
    if not folder.exists():
        if (GEN / "PAUSE").exists() or any(
            shutil.disk_usage(p).free < n * 1024**3
            for p, n in [(local.ROOT, 12), (local.WORK, 128)]
        ):
            return "paused"
        invoke("worker", iid, group)
    f = folder / "generation-status.json"
    return old.read(f)["status"] if f.exists() else "incomplete"


def queue():
    with (
        (GEN / "batch.lock").open("a") as lock,
        ThreadPoolExecutor(8) as pool,
        ThreadPoolExecutor(2) as grading,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for pair in STAGES:
            scores = []
            for tasks in [TASKS[:1], TASKS[1:]]:
                jobs = {pool.submit(runone, i, g): (i, g) for i in tasks for g in pair}
                passed = True
                for future in as_completed(jobs):
                    iid, group = jobs[future]
                    result = future.result()
                    print(group, iid, result, flush=True)
                    if result == "closed":
                        scores.append(grading.submit(grade, iid, group))
                    else:
                        passed = False
                if not passed:
                    break
            for job in scores:
                if job.result() not in ("already_scored", "scored"):
                    passed = False
            if not passed:
                raise RuntimeError(f"Review technical stops before advancing past {pair}")


def main():
    os.umask(0o077)
    cmd, *args = sys.argv[1:]
    if cmd == "setup":
        return setup()
    if old.read(PLAN) != protocol():
        raise RuntimeError("Deployment drift")
    if cmd == "go":
        return queue()
    iid, group = args
    if iid not in TASKS or group.removesuffix("-delivery") not in [
        g for pair in STAGES for g in pair
    ]:
        raise ValueError(args)
    if cmd == "worker":
        return generate(iid, group)
    if cmd in ("score", "official"):
        return score()
    raise ValueError(cmd)


if __name__ == "__main__":
    main()
