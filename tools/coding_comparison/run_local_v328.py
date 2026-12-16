"""Two independent continuations per natural v327 checkpoint, differing only at activation."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as tools
from report_local_v318 import read

ROOT = local.ROOT
V = "osa-local-v328"
ART = ROOT / "artifacts/local-v328"
WORK = ROOT / "runs/local-v328"
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
SOURCE = ART.with_name("local-v327")
PLAN = ART / "protocol.json"
FROZEN = ART / "preregistration.json"
ARMS = ["KEEP", "CHANGE"]
BASE = read(SOURCE / "protocol.json")
CUTS = {
    r["task"]: r
    for r in read(SOURCE / "comparison/summary.json")["cuts"]
    if r["task"].endswith(("-13647", "-10614", "-13328"))
}
ROWS = {r["instance_id"]: r for r in BASE["rows"] if r["instance_id"] in CUTS}
assert len(ROWS) == 3


def boundary(task):
    return (
        WORK.with_name("local-v327")
        / "generation/Q-D"
        / task
        / "episode/natural-boundaries"
        / str(CUTS[task]["step"])
    )


def run(task, arm, probe, *, revised=False):
    import run_team_v315 as b
    from proworksim import software_sdk_resume_v203_3_4 as sdk
    from proworksim import software_team_v328 as team
    from proworksim.software_context_builder_v230 import identity

    seed = CUTS[task]
    folder = boundary(task)
    cp = folder / "checkpoint"
    state = read(folder / "resume-state.json")
    proposal = read(folder / "selected-proposal.json")
    assert proposal["choice"] == seed["candidate"] and state["base_hash"] == seed["graph_hash"]
    row = ROWS[task]
    prefix = 5_000_000 - seed["remaining"]
    limit = 5_000_000 - seed["opening"]
    spec = BASE["behavior_scope"][task]
    if revised:
        from proworksim import software_team_v328_1 as profile

        strategy = profile.Strategy(True)
    else:
        profile = team
        strategy = team.prev.Strategy(True)
    layer = local.runtime(b, strategy, spec, arm)
    strategy.solo = False
    stack = profile.workflow(strategy, spec, 5_000_000)
    stack.organization_id = "FREE2"
    root = (WORK / "dry" / str(probe) if probe else GEN) / arm / task
    root.mkdir(parents=True, exist_ok=False)
    ep = root / "episode"
    trail = b.r.pilot.VersionTrail(ep)
    trail.ada_candidates = []
    fn, _ = layer.stream.runtime_generate(trail, team_tokens=limit)
    policy = fn.__globals__["policy"]
    generate = b.old.bind(fn, workflow=stack)
    meter = local.Meter(row, arm, seed["remaining"], root)
    if probe:

        def no_inference(*args, **kw):
            raise RuntimeError("Probes cannot dispatch")

        meter.call = no_inference

    class StopProbe(BaseException):
        pass

    class Resume:
        account_prefix_strategy = True

        def __init__(self, checkpoint, condition, mode):
            self.checkpoint = checkpoint

        def attach(self, w, rt, task, out, signals, public):
            self.w = trail.world = w
            self.rt = trail.rt = rt

        def resume(self, facts):
            w, rt = self.w, self.rt
            checkpoint, proof = sdk.read(cp)
            assert proof["identity"] == seed["checkpoint"] and rt.opportunities == seed["step"]
            assert facts["prefix_osa_tokens"] == seed["osa"]
            ctrl = checkpoint["control_state"]
            sdk.original.apply(w, ctrl["world"])
            sdk.original.apply(trail, ctrl["trail"])
            # The parent graph references are not a live local event cursor.
            # Start a branch-local chain anchored to the immutable checkpoint.
            parent_refs = trail.latest
            trail.latest = None
            trail.snapshot(
                w,
                rt.opportunities,
                "restored_prefix",
                dict(parent=parent_refs, checkpoint=proof["identity"]),
            )
            graph = policy.snapshot(w)
            assert graph == state["organization_graph"], "restored organization differs"
            assert rt.team_budget.snapshot()["charged_tokens"] == seed["prefix"]
            assert set(rt.policies) == set(checkpoint["workers"])
            before = dict(
                identity=proof["identity"],
                remaining=seed["remaining"],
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
            if not probe:
                # The probe includes full source identities, conversation IDs and SDK schemas.
                expected = read(FROZEN)["restore_controls"][task]
                assert canonical(before) == expected["restored_digest"], "different live prefix"
            decision = proposal if arm == "CHANGE" else dict(choice="KEEP")
            receipt = policy.apply(w, rt, state, decision)
            assert receipt["status"] == arm, str(receipt)[:300]
            if arm == "CHANGE":
                # Already active edges are elided by the controller. Match
                # the actual original receipt, including the exact review target.
                original = read(
                    folder.parents[1] / "decisions" / f"{seed['step']:04d}" / "decision.json"
                )
                for key in (
                    "completed",
                    "version_before",
                    "version_after",
                    "verification_targets",
                    "after",
                ):
                    assert receipt.get(key) == original.get(key), key
            else:
                assert policy.snapshot(w) == graph
            local.dump(ep / "activation.json", receipt)
            trail.snapshot(w, rt.opportunities, "restored_" + arm)
            if probe:
                raise StopProbe()
            selected = state["candidates"][seed["candidate"]]
            targets = read(
                folder.parents[1] / "decisions" / f"{seed['step']:04d}" / "decision.json"
            ).get("verification_targets", [])
            self.origin = dict(
                producer=selected["producer"],
                consumer=selected["consumer"],
                reviewer_source=targets[0]["own_source"] if targets else None,
            )
            local.dump(ep / "comparison-origin.json", self.origin)
            return {}

        def observe(self, o, facts):
            val = (o.get("response") or {}).get("result") or {}
            if (o.get("decision") or {}).get("action") in (
                "run_tests",
                "run_patch_review_tests",
            ) and val.get("executed"):
                log = ep / "actor/case-commands.jsonl"
                if log.exists():
                    trail.deliver(json.loads(log.read_bytes().splitlines()[-1]), "worker check")
            actor = o.get("worker_id")
            ref = (
                self.w.org_current_identity(actor)["source_reference"]
                if actor in self.rt.policies
                else None
            )
            record = team.follow_through(self.rt.opportunities, o, self.origin, ref)
            with (ep / "follow-through.jsonl").open("a") as stream:
                stream.write(json.dumps(record) + "\n")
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
        raise ValueError(str(result)[-1800:])
    status = dict(
        condition=arm,
        instance_id=task,
        episode=str(ep.relative_to(ROOT)),
        inherited_tokens=prefix,
        logical_tokens=meter.tokens + prefix,
        new_tokens=meter.tokens,
        status=result["status"],
        termination=result.get("termination"),
        error=result.get("error"),
        finished=time.time(),
    )
    if result.get("cleanup_errors") or (
        result["status"] == "closed"
        and result["logical_tokens"] + seed["opening"] != status["logical_tokens"]
    ):
        status.update(status="technical_unknown", error="Cleanup or charge mismatch")
    local.dump(root / "generation-status.json", status)
    print(status, flush=True)


def canonical(value):
    import hashlib

    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def digest(path):
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def configuration(*, sdk_art=None):
    sdk_art = sdk_art or ART
    sources = [
        Path(__file__),
        *(ROOT / "src/proworksim" / ("software_team_" + v + ".py") for v in ("v327", "v328")),
    ]
    sources.extend(
        Path(__file__).with_name(name + ".py")
        for name in [
            "local_inference_v318",
            "score_verified25",
            "score_windows_v314",
            "batch_local_v318",
            "queue_local_v326",
            "report_local_v318",
            "peer_trial_v326",
            "monitor_local_v324",
            "check_local_v328",
            "probe_local_v328",
            "serve_local_v318",
            "check_thinking_v326",
        ]
    )
    sources.extend(
        [
            SOURCE / "protocol.json",
            SOURCE / "controls.json",
            sdk_art / "replay.json",
            sdk_art / "sdk-Q.json",
        ]
    )
    assert read(sdk_art / "sdk-Q.json")["submission_checked"]
    controls = {
        (x["task"], x["control"]): x["result"]["resolved"] for x in read(SOURCE / "controls.json")
    }
    sites = {}
    for task, c in CUTS.items():
        assert controls[task, "empty"] is False and controls[task, "gold"] is True
        folder = boundary(task)
        assert read(folder / "checkpoint/manifest.json")["identity"] == c["checkpoint"]
        sites[task] = dict(
            **c,
            files={
                n: digest(folder / n)
                for n in [
                    "eligibility.json",
                    "resume-state.json",
                    "selected-proposal.json",
                    "checkpoint/manifest.json",
                ]
            },
        )
    return dict(
        version=V,
        pilot=list(ROWS),
        rows=list(ROWS.values()),
        sites=sites,
        design="One isolated decision at each development site. Keep or activate the exact saved choice, then freeze both. Identical v328 worker tools and no additional OSA, training, C/N or outside inference.",
        endpoints="All three paired code and correct delivery outcomes; compare suffix tokens, added information, edits, verification on assigned version and exact product adoption. No retry or filtering on success.",
        stages=[ARMS],
        routes={a: [None, "Q"] for a in ARMS},
        sources={s.name: digest(s) for s in sources},
        **{
            k: BASE[k]
            for k in (
                "models",
                "team_tokens",
                "context",
                "max_input",
                "max_output",
                "temperature",
                "top_p",
                "thinking",
                "seed",
                "mode",
                "summary_events",
            )
        },
    )


def controls(label):
    out = {}
    for task, site in CUTS.items():
        data = {}
        for branch in ARMS:
            # Later CPU-only probe directories may contain just the repaired branch.
            d = next(
                path
                for key in reversed(label.split(","))
                if (path := WORK / "dry" / key / branch / task / "episode").is_dir()
            )
            x = read(d / "activation.json")
            result = read(d / "result.json")
            assert (
                x["status"] == branch
                and not result.get("cleanup_errors")
                and not result.get("error")
            )
            assert not (d.parent / "local-calls.json").exists()
            assert read(d / "actor/cleanup.json")["owned_actor_removed"]
            assert (d / "graph-history.jsonl").is_file()
            data[branch] = read(d / "restored.json")
            assert (
                data[branch]["identity"] == site["checkpoint"]
                and data[branch]["remaining"] == site["remaining"]
            )
            if branch == "CHANGE":
                orig = read(
                    boundary(task).parents[1]
                    / "decisions"
                    / f"{site['step']:04d}"
                    / "decision.json"
                )
                assert all(
                    x.get(k) == orig.get(k)
                    for k in (
                        "completed",
                        "version_before",
                        "version_after",
                        "verification_targets",
                        "after",
                    )
                )
        assert data["KEEP"] == data["CHANGE"], task
        out[task] = dict(
            same_origin=True,
            identity=data["KEEP"]["identity"],
            members=len(data["KEEP"]["sessions"]),
            remaining=site["remaining"],
            historical_activation=True,
            restored_digest=canonical(data["KEEP"]),
            model_calls=0,
        )
    return out


def prepare(label, spec=None):
    if spec is None:
        p = configuration()
        p["restore_controls"] = controls(label)
    else:
        p = spec
    if FROZEN.exists():
        assert p == read(FROZEN)
    else:
        local.dump(FROZEN, p)
    for dest in [GEN, GEN.parents[1] / "scores" / V]:
        storage = WORK / dest.parent.name
        storage.mkdir(exist_ok=True)
        if not dest.is_symlink():
            dest.symlink_to(storage, target_is_directory=True)
        assert dest.resolve() == storage
    (GEN / "logs").mkdir(exist_ok=True)


def setup(n):
    import peer_trial_v326 as repeat

    p = read(FROZEN)
    local.WORK = WORK
    devices = read(WORK / "capacity.json")
    assert len(devices) == n and 1 <= n <= 3
    for i in range(n):
        local.REPLICA = i
        info = local.request("Q", "/v1/models")["data"]
        assert [(x["id"], x["max_model_len"]) for x in info] == [(local.model("Q"), 131072)]
        probe = read(WORK / f"runtime-Q-{i}/thinking-probe/result.json")
        assert probe["enabled"] and probe["observed"] and probe["tool_ok"]
    lanes = repeat.concurrency(devices)
    order = sorted(range(n), key=lambda i: -lanes[i])
    p.update(
        replicas_per_model=n,
        workers_by_replica=lanes,
        graders=3,
        kv_tokens=devices,
        task_replica={task: order[j % n] for j, task in enumerate(ROWS)},
    )
    assert not PLAN.exists()
    local.dump(PLAN, p)


def score(entry=__file__):
    import score_windows_v314 as scoring
    from batch_local_v318 import invoke as batch_invoke

    old = scoring.old
    invoke = old.bind(batch_invoke, RUNNER=Path(entry), GEN=GEN)
    old.bind(
        scoring.run, TASKS=list(ROWS), V=V, GEN=GEN, PLAN=PLAN, ROWS=ROWS, invoke=invoke, ARMS=ARMS
    )()


def main():
    os.umask(0o077)
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        return prepare(args[0])
    if cmd in ("verify", "setup", "worker", "score", "official"):
        spec = read(FROZEN)
        assert {k: v for k, v in spec.items() if k != "restore_controls"} == configuration()
        if cmd == "verify":
            return
        if cmd == "setup":
            return setup(int(args[0]))
        assert all(read(PLAN)[k] == v for k, v in spec.items())
        if cmd in ("official", "score"):
            return score()
    if cmd in ("probe", "worker"):
        task, arm = args[:2]
        assert task in ROWS and arm in ARMS
        idx = 0 if cmd == "probe" else read(PLAN)["task_replica"][task]
        tools.install(local, idx, max_replicas=4)
        local.VERSION = "local-v328"
        local.WORK = WORK
        local.ROUTES = {a: (None, "Q") for a in ARMS}
        local.configure("Q")
        run(task, arm, args[2] if cmd == "probe" else None)
        return
    raise ValueError(cmd)


if __name__ == "__main__":
    main()
