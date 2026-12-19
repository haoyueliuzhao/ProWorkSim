"""One organization decision at a pre-registered boundary. No online re-planning."""

import os
import sys
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_local_v335 as pilot
import run_local_v336 as experiment
from pilot_gpu_v336 import invoke

ROOT, read = pilot.ROOT, pilot.read
WORK = pilot.WORK.with_name("local-v337")
ART = ROOT / "artifacts/local-v337"
PLAN = ART / "protocol.json"
GEN = pilot.folder(318).with_name("osa-local-v337")
ARMS = ("KEEP", "ADAPT")
SITES = read(experiment.PROTOCOL)["sites"][:4]
TASKS = [s["task"] for s in SITES]


def prepare():
    WORK.mkdir(exist_ok=True)
    for link, storage in [
        (ROOT / "runs/local-v337", WORK),
        (GEN, WORK / "generation"),
        (GEN.parents[1] / "scores" / GEN.name, WORK / "scores"),
    ]:
        storage.mkdir(exist_ok=True)
        if not link.is_symlink():
            link.symlink_to(storage, target_is_directory=True)
        assert link.resolve() == storage
    for sub in ["logs", "scratch"]:
        (GEN / sub).mkdir(exist_ok=True)


def run(idx, arm, slot, probe=None):
    from proworksim import software_sdk_resume_v203_3_4 as sdk
    from proworksim import software_coding_store as storage
    from proworksim.software_context_builder_v230 import identity
    from proworksim import (
        software_factorial_v309 as shared,
        software_organization_context_v313 as context,
    )
    from proworksim import software_team_v337 as team

    seed = SITES[idx]
    task = seed["task"]
    folder = pilot.WORK / "generation/Q-D" / task / "episode/natural-boundaries" / str(seed["step"])
    cp = folder / "checkpoint"
    state = read(folder / "resume-state.json")
    assert pilot.digest(folder / "resume-state.json") == seed["state"]
    cfg = pilot.configure(slot, 318)
    cfg.GEN = GEN
    cfg.V = GEN.name
    b, local = cfg.b, cfg.local
    local.WORK = WORK
    row = cfg.ROWS[task]
    spec = b.scope(task)
    pk = b.packet(row)
    decision = dict(choice="KEEP")
    charge = 0
    if probe != "smoke":
        r = read(WORK / "decisions" / "R1" / task / "decision.json")
        assert (
            r["task"] == task
            and r["step"] == seed["step"]
            and r["status"] in {"CHANGE", "KEEP", "ABSTAIN"}
        )
        charge = r["tokens"]
        if arm == "ADAPT" and r["status"] == "CHANGE":
            key = r["choice"]
            assert state["candidates"][key]["operations"] == r["operations"]
            decision = shared.choice_data(state, key, r["gap"], r["review"])
            decision["product"] = context.menu(state)[1][key]
    prefix = 5_000_000 - seed["remaining"] + charge
    limit = 5_000_000 - seed["opening"] - charge
    strategy = team.Strategy(True)
    layer = local.runtime(b, strategy, spec, "Q-D")
    strategy.solo = False
    strategy.public = dict(issue=pk["issue"], obligations=pk["obligations"], behaviors=spec)
    stack = team.workflow(strategy, spec, "B", 5_000_000)
    stack.organization_id = "FREE2"
    root = (WORK / "dry" / probe if probe else GEN) / arm / task
    root.mkdir(parents=True, exist_ok=False)
    ep = root / "episode"
    trail = b.r.pilot.VersionTrail(ep)
    trail.ada_candidates = []
    fn, _ = layer.stream.runtime_generate(trail, team_tokens=limit)
    policy = fn.__globals__["policy"]
    generate = b.old.bind(fn, workflow=stack)
    meter = local.Meter(row, arm, seed["remaining"] - charge, root)
    local.ROUTES[arm] = ("Q", "Q")
    if probe:

        def forbid(*args, **kwargs):
            raise RuntimeError("No inference in a probe")

        meter.call = forbid

    class StopProbe(BaseException):
        pass

    class Resume:
        account_prefix_strategy = True

        def __init__(self, checkpoint, condition, mode):
            self.checkpoint = checkpoint

        def attach(self, w, rt, task, out, signals, public):
            self.w = trail.world = strategy.world = w
            self.rt = trail.rt = rt

        def resume(self, facts):
            w, rt = self.w, self.rt
            checkpoint, proof = sdk.read(cp)
            assert proof["identity"] == seed["checkpoint"] and rt.opportunities == seed["step"]
            assert facts["prefix_osa_tokens"] == seed["osa"]
            ctrl = checkpoint["control_state"]
            sdk.original.apply(w, ctrl["world"])
            sdk.original.apply(trail, ctrl["trail"])
            with w.store.lock():
                w._software()["case"]["member_limits"].update(
                    max_live_members=4, max_cumulative_births=4
                )
                w.store.save(w.state)
            storage.install(w)
            parent_refs = trail.latest
            trail.latest = None
            trail.snapshot(
                w,
                rt.opportunities,
                "restored_prefix",
                dict(parent=parent_refs, checkpoint=proof["identity"]),
            )
            graph = policy.snapshot(w)
            assert graph == state["organization_graph"], "wrong restored graph"
            assert rt.team_budget.snapshot()["charged_tokens"] == seed["prefix"]
            assert set(rt.policies) == set(checkpoint["workers"])
            before = dict(
                identity=proof["identity"],
                remaining=meter.limit,
                graph=identity(graph),
                versions={m: w.org_current_identity(m) for m in rt.policies},
                sessions={m: str(v.conversation.id) for m, v in rt.policies.items()},
                toolsets={m: identity(v.definitions) for m, v in rt.policies.items()},
                opportunity=rt.opportunities,
                scheduled=rt.schedule.position,
                public_test_calls=rt.prepared.source_provider.runner.calls,
            )
            assert before["sessions"] == {
                m: str(s["conversation_id"]) for m, s in checkpoint["workers"].items()
            }
            assert before["public_test_calls"] == checkpoint["public_test_calls"]
            local.dump(ep / "restored.json", before)
            receipt = policy.apply(w, rt, state, decision)
            local.dump(ep / "activation.json", receipt)
            expected = "KEEP" if decision["choice"] == "KEEP" else "CHANGE"
            assert receipt["status"] == expected, str(receipt)[:300]
            if expected == "KEEP":
                assert policy.snapshot(w) == graph
            trail.snapshot(w, rt.opportunities, "restored_" + arm)
            local.dump(ep / "activated-graph.json", dict(graph=identity(policy.snapshot(w))))
            if probe:
                raise StopProbe()
            validation = read(WORK / "checks" / (task + ".json"))
            assert (
                identity(before) == validation["restored"]
                and identity(policy.snapshot(w)) == validation[arm]
            )
            return {}

        def observe(self, o, facts):
            val = (o.get("response") or {}).get("result") or {}
            action = o.get("decision") or {}
            if action.get("action") in ("run_tests", "run_patch_review_tests") and val.get(
                "executed"
            ):
                log = ep / "actor/case-commands.jsonl"
                if log.exists():
                    trail.deliver(json.loads(log.read_bytes().splitlines()[-1]), "worker check")
            with (ep / "follow-through.jsonl").open("a") as f:
                f.write(
                    json.dumps(
                        dict(
                            step=self.rt.opportunities,
                            actor=o.get("worker_id"),
                            action=action.get("action"),
                            ok=(o.get("response") or {}).get("ok"),
                            version=self.w.control()["version"],
                        )
                    )
                    + "\n"
                )
            trail.snapshot(self.w, self.rt.opportunities, "worker")
            return {}

    local.dump(
        root / "started.json",
        dict(task=task, arm=arm, time=time.time(), checkpoint=seed["checkpoint"]),
    )
    try:
        generate(row, ep, meter, checkpoint=cp, dynamic=False, mode="K", observer_type=Resume)
    except StopProbe:
        assert not read(ep / "result.json").get("cleanup_errors") and meter.tokens == 0
        print(task, arm, "restored, activated, no inference")
        return
    result = read(ep / "result.json")
    if probe:
        raise ValueError(str(result)[-2300:])
    status = dict(
        condition=arm,
        instance_id=task,
        episode=str(ep.relative_to(ROOT)),
        inherited_tokens=prefix - charge,
        decision_tokens=charge,
        logical_tokens=meter.tokens + prefix,
        new_tokens=meter.tokens,
        status=result["status"],
        termination=result.get("termination"),
        error=result.get("error"),
        finished=time.time(),
    )
    if result.get("cleanup_errors") or (
        result["status"] == "closed"
        and result["logical_tokens"] + seed["opening"] + charge != status["logical_tokens"]
    ):
        status.update(status="technical_unknown", error="cleanup or charge mismatch")
    local.dump(root / "generation-status.json", status)
    print(status, flush=True)


def call(op, i, g, *args):
    return invoke("v337", [op, i, g, *args], GEN / "logs" / f"{op}-{g}-{i}.log")


def score(iid, arm):
    import panel_v335 as panel
    import score_windows_v314 as scorer

    panel.source.install_scorer()
    rows = {r["instance_id"]: r for r in read(panel.PANEL)["rows"] if r["instance_id"] in TASKS}
    panel.old.bind(
        scorer.run,
        GEN=GEN,
        V=GEN.name,
        PLAN=panel.PANEL,
        TASKS=TASKS,
        ROWS=rows,
        invoke=call,
        ARMS=ARMS,
    )()


def proof(idx, label):
    from proworksim.software_context_builder_v230 import identity

    task = TASKS[idx]
    facts = {}
    for arm in ARMS:
        ep = WORK / "dry" / label / arm / task / "episode"
        before = identity(read(ep / "restored.json"))
        assert facts.setdefault("restored", before) == before
        facts[arm] = read(ep / "activated-graph.json")["graph"]
    assert facts["KEEP"] == read(ep / "restored.json")["graph"]
    r = read(WORK / "decisions/R1" / task / "decision.json")
    assert (facts["ADAPT"] != facts["KEEP"]) == (r["status"] == "CHANGE")
    facts.update(charge=r["tokens"], status=r["status"])
    experiment.archive(WORK / "checks" / (task + ".json"), facts)
    return True


def queue(slots):
    from decision_v336b import DEST
    from concurrent.futures import as_completed
    import traceback

    lane = [int(k) for k, v in slots.items() for _ in range(v // 2)]
    assert lane and not list(DEST.glob("R?/*/decision.json"))

    def paired(i, worker, arms):
        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(worker, arms[:: (-1 if i % 2 else 1)]))

    def decisions(i):
        for j in range(i, 8, len(lane)):
            if (WORK / "PAUSE").exists():
                return
            print(
                "decision",
                j,
                paired(j, lambda a: call("decision", j, a, lane[i]), ["R0", "R1"]),
                flush=True,
            )

    def probes(j):
        r = read(DEST / "R1" / TASKS[j] / "decision.json")
        if r["status"] not in ("CHANGE", "KEEP", "ABSTAIN"):
            print("not actionable", j, r["status"], flush=True)
            return False
        if any(paired(j, lambda a: call("probe", j, a, "paired"), ARMS)):
            print("probe failure", j, flush=True)
            return False
        ok = proof(j, "paired")
        print("paired restoration", j, ok, flush=True)
        return ok

    def phase(fn, items, n):
        good = []
        with ThreadPoolExecutor(n) as pool:
            jobs = {pool.submit(fn, i): i for i in items}
            for job in as_completed(jobs):
                try:
                    if job.result():
                        good.append(jobs[job])
                except Exception:
                    traceback.print_exc()
        return sorted(good)

    phase(decisions, range(len(lane)), len(lane))
    outputs = [read(d) for d in sorted(DEST.glob("R?/*/decision.json"))]
    experiment.archive(DEST / "results.json", outputs)
    if len(outputs) != 16 or (WORK / "PAUSE").exists():
        raise ValueError("Review decision coverage")
    admitted = phase(probes, range(4), 2)
    print("eligible", admitted, flush=True)
    with ThreadPoolExecutor(2) as grades:

        def worker(i):
            for j in admitted[i :: len(lane)]:
                if (WORK / "PAUSE").exists():
                    return

                def branch(a):
                    rc = call("run", j, a, lane[i])
                    status = GEN / a / TASKS[j] / "generation-status.json"
                    if status.exists() and read(status)["status"] == "closed":
                        grades.submit(call, "score", TASKS[j], a)
                    print("worker", j, a, rc, flush=True)

                paired(j, branch, ARMS)

        phase(worker, range(len(lane)), len(lane))
    completed = [(t, a) for t in TASKS for a in ARMS if (GEN / a / t / "endpoints.json").exists()]
    experiment.archive(WORK / "summary.json", dict(admitted=admitted, completed=completed))
    print("graded", len(completed), flush=True)
    if len(completed) != 2 * len(admitted):
        raise RuntimeError("See isolated branch logs")


def freeze():
    import decision_v336b as revised
    from proworksim import software_team_v337 as team

    pilot.verify()
    files = [
        Path(__file__).resolve(),
        Path(team.__file__),
        Path(revised.__file__),
        ROOT / "src/proworksim/software_stream_retention_v276.py",
        experiment.PROTOCOL,
        ART / "design.md",
    ]
    first = read(experiment.PROTOCOL)
    assert all(pilot.digest(ROOT / p) == v for p, v in first["sources"].items())
    hashes = []
    for s in first["sites"]:
        both, opts = experiment.inputs(s)
        hashes.append(
            [experiment.hash_json(revised.wire(d, revised.options_for(d, opts))) for d in both]
        )
    experiment.archive(
        PLAN,
        dict(
            sources={
                **first["sources"],
                **{str(x.relative_to(ROOT)): pilot.digest(x) for x in files},
            },
            requests=hashes,
            sites=SITES,
            arms=ARMS,
        ),
    )
    print("frozen", TASKS)


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "freeze":
        freeze()
    else:
        plan = read(PLAN)
        assert all(pilot.digest(ROOT / p) == v for p, v in plan["sources"].items())
        if op == "queue":
            prepare()
            queue(json.loads(args[0]))
        elif op == "decision":
            import decision_v336b as revised

            i, a, slot = args
            assert a in ("R0", "R1")
            revised.dispatch(
                read(experiment.PROTOCOL)["sites"][int(i)],
                a,
                int(slot),
                plan["requests"][int(i)][int(a == "R1")],
            )
        elif op in ("probe", "run"):
            i, a, label = args
            assert 0 <= int(i) < 4 and a in ARMS
            if op == "run":
                assert (WORK / "checks" / (TASKS[int(i)] + ".json")).exists()
                run(int(i), a, int(label))
            else:
                assert label.isalnum()
                run(int(i), a, 0, label)
        elif op in ("score", "official"):
            score(*args)
        else:
            raise ValueError(op)
