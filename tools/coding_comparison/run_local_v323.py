"""Full Qwen comparison. One physical opening per task across I and D."""

import sys
from pathlib import Path
from types import SimpleNamespace
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy


def configure(version):
    if version not in ("v323", "v324", "v326", "v326r1", "v327", "v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5"):
        raise ValueError("Unknown team version")
    PLAN = local.ROOT / f"artifacts/local-{version}/protocol.json"
    REPLICA = 0
    if sys.argv[1] == "worker":
        REPLICA = json.loads(PLAN.read_bytes())["task_replica"][sys.argv[2]]
    policy.install(local, REPLICA, max_replicas=4 if version != "v323" else 2)
    local.VERSION = "local-" + version
    import peer_trial_v326 as repeat

    local.WORK = repeat.folder(version) if version in repeat.FRACTIONS else local.WEIGHTS / version
    local.ROUTES = {"Q-S": (None, "Q"), "Q-K": (None, "Q"), "Q-I": ("Q", "Q"), "Q-D": ("Q", "Q")}
    if sys.argv[1] == "worker":
        local.configure("Q")
    import run_local_v318 as run
    import prepare_local_v323 as intake
    from proworksim import software_team_v322 as common

    if version in ("v326", repeat.VERSION):
        import qualify_local_v326 as intake
        from proworksim import software_team_v325 as team

        local.ROUTES = {arm: (None, "Q") for arm in intake.ARMS}
    elif version in ("v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5"):
        import prepare_local_v330 as intake
        if version == "v333r5":
            from proworksim import software_team_v333r5 as team
        else:
            from proworksim import software_team_v329 as team
    elif version == "v327":
        import prepare_local_v327 as intake
        from proworksim import software_team_v327 as team
    elif version == "v324":
        from proworksim import software_team_v324 as team
    else:
        team = common
    from proworksim import (
        software_organization_world_v211,
        software_assignment_contract,
        software_organization_patch_v247,
    )

    b, old = run.b, run.old
    run.team = team
    run.TASKS = intake.TASKS
    run.STAGES = [("Q-D",)] if version in ("v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5") else [tuple(intake.ARMS)]
    run.ROWS = {r["instance_id"]: r for r in old.read(intake.PANEL)["rows"]}
    run.score = old.bind(run.score, TASKS=run.TASKS, ROWS=run.ROWS, ARMS=intake.ARMS)
    b.BASE = intake.DEST
    b.scope = lambda i: intake.scope_map[i]
    b.packet = old.bind(
        b.r.packet, packet0=old.bind(old.packet, DEST=b.BASE, INPUTS=b.BASE / "inputs")
    )
    b.start_wire = old.bind(b.start_wire, scope=b.scope)
    if version == "v327":
        opening_wire = b.start_wire

        def start(pk):
            wire = opening_wire(pk)
            wire["messages"][0]["content"] += "\n" + team.OPENING
            wire["max_tokens"] = 4096
            return wire

        b.start_wire = start
    if version in ("v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5"):
        b.start_wire = lambda pk: team.start_wire(pk, b.scope(pk["task"]))
        from batch_local_v318 import invoke
        run.score = old.bind(run.score, invoke=old.bind(invoke, RUNNER=run.entry, GEN=run.GEN))
    b.multi_observer = old.bind(
        b.multi_observer,
        revised=team,
        r=SimpleNamespace(observer=old.bind(b.r.observer, scope=b.scope)),
    )
    b.observer = old.bind(b.observer, scope=b.scope, multi_observer=b.multi_observer)

    def protocol():
        p = standard()
        count = old.read(PLAN)["replicas_per_model"] if PLAN.exists() else int(sys.argv[2])
        if count not in (range(1, 5) if version != "v323" else (1, 2)):
            raise ValueError("Replica count outside panel limit")
        for f in [
            Path(m.__file__)
            for m in (
                run,
                intake,
                policy,
                policy.prior,
                common,
                common.legacy,
                common.legacy.base,
                software_organization_world_v211,
                software_assignment_contract,
                software_organization_patch_v247,
            )
        ] + [
            Path(__file__).with_name(name + ".py")
            for name in (
                "batch_local_v318",
                "score_verified25",
                "score_transport_local_v318",
                "submission_parser_v320",
                "grade_evidence_v321",
                "run_reassess_v310_1",
                "run_adaptive_v309",
                "serve_local_v318",
            )
        ]:
            p["sources"][f.name] = old.digest(f)
        for iid, row in run.ROWS.items():
            pk = b.packet(row)
            assert pk["task"] == iid and pk["team_tokens"] == run.TEAM
            b.start_wire(pk)
            b.r.base.graph(pk)
        p.update(
            replicas_per_model=count,
            workers_per_replica=4,
            graders=4,
            max_input=local.INPUT,
            summary_events=local.SUMMARY_EVENTS,
            task_replica={t: i % count for i, t in enumerate(intake.TASKS)},
            behavior_scope=intake.scope_map,
            design="Fresh Verified tasks, one Qwen backbone. D vs S primary, D vs I and D vs K paired. I and D share the opening, full charge in both logical budgets. No experience, training, C/N or remote inference.",
            sampling="non-thinking native template, required function calls one at a time, no explicit stop override, pws_v320 parser",
        )
        if version == "v324":
            p["design"] = (
                "Repeated v323 development tasks, v324 handoff guidance and correction turns. "
                + p["design"].replace("Fresh Verified tasks, ", "")
            )
            p["sources"][Path(__file__).name] = old.digest(Path(__file__))
        if version in ("v326", repeat.VERSION):
            p.update(
                mode="BF16 thinking",
                sampling="Qwen native thinking template, single required function, pws_v320 tool parser, qwen3 reasoning parser",
                thinking=dict(
                    enable_thinking=True,
                    reasoning_parser="qwen3",
                    roles=["worker", "condenser"],
                    accounting="Reasoning is a subset of completion_tokens. Raw usage retained locally; only final content and tool calls enter SDK history.",
                ),
                design="Eight fresh Verified development tasks. All arms use the identical fixed K pair. No strategy, learning, C/N, training or remote inference.",
                treatments={
                    "Q-A": "ordinary",
                    "Q-B": "independent prompt",
                    "Q-C": "evidence view",
                    "Q-D": "prompt and view",
                },
                primary="Per task: new peer evidence or implementation, supported by a distinct source before exposure to the same claim, adopted by signer with traceable effect. Ambiguous cases stay unconfirmed.",
                continuation="Proceed to v327 only if D has more confirmed complementary tasks than A and at least as many as B and C, with no fewer correct deliveries than A. D tied with A or unresolved primary cases require review.",
                admission="v325 controls and v326 environment qualified before inference. No score-selected retries.",
            )
            for file in [
                Path(__file__),
                Path(run.entry),
                Path(run.entry).with_name("queue_local_v326.py"),
                Path(run.entry).with_name("check_thinking_v326.py"),
                Path(run.entry).with_name("report_local_v318.py"),
                Path(run.entry).with_name("monitor_local_v324.py"),
                Path(team.prior.__file__),
                Path(team.integrity.__file__),
                Path(intake.first.__file__),
                local.ROOT / "tools/run_dynamic_panel_v248.py",
                local.ROOT / "artifacts/local-v325/replay.json",
            ]:
                p["sources"][file.name] = old.digest(file)
        if version == repeat.VERSION:
            p.update(
                design="Repeat the same eight v326 tasks from original repositories, fixed pairs only. Shared peer integrity fixes. No OSA, learning or remote inference.",
                admission="Reuse the qualified v326 environment controls, check the revised SDK, KV capacity and live thinking before dispatch.",
                controls=old.digest(intake.DEST / "qualified-controls.json"),
                minimum_kv_tokens=repeat.MIN_CACHE,
                concurrency="Per replica min(4, floor(measured KV tokens / 131072))",
                gpu_memory_fraction=repeat.FRACTION,
                previous_protocol=old.digest(intake.DEST / "protocol.json"),
            )
            for file in [Path(repeat.__file__), Path(__file__).with_name("run_local_v326.py")]:
                p["sources"][file.name] = old.digest(file)
            for branch in ("update", "divergence"):
                sdk = local.ROOT / "artifacts/local-v326.1" / branch / "sdk-Q.json"
                assert old.read(sdk)["submission_checked"]
                p["sources"][branch + "-sdk.json"] = old.digest(sdk)
            if sys.argv[1] not in ("freeze", "verify"):
                sizes = old.read(repeat.WORK / "capacity.json")
                if len(sizes) != count:
                    raise RuntimeError("Unmatched replicas")
                p.update(kv_tokens=sizes, workers_by_replica=repeat.concurrency(sizes))
            orig = old.read(intake.DEST / "protocol.json")
            for field in (
                "pilot",
                "rows",
                "stages",
                "routes",
                "sampling",
                "context",
                "max_input",
                "max_output",
                "seed",
                "temperature",
                "top_p",
                "team_tokens",
                "thinking",
                "model_manifest",
                "behavior_scope",
            ):
                if orig[field] != p[field]:
                    raise ValueError("Panel drift: " + field)
        if version in ("v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5"):
            from run_local_v330 import pilot_protocol
            return pilot_protocol(p,run,intake,team,repeat,count)
        if version == "v327":
            from run_local_v327 import pilot_protocol

            return pilot_protocol(p, run, intake, team, repeat, count)
        return p

    standard = run.protocol
    run.protocol = protocol

    return run


def main(version="v323"):
    run = configure(version)
    if sys.argv[1] == "setup":
        count = int(sys.argv[2])
        if not 1 <= count <= (4 if version != "v323" else 2):
            raise ValueError("Invalid replica count")
        for replica in range(count):
            local.REPLICA = replica
            data = local.request("Q", "/v1/models")["data"]
            assert [(d["id"], d["max_model_len"]) for d in data] == [
                (local.model("Q"), local.WINDOW)
            ]
        if version in ("v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5"):
            control = run.ART.with_name(run.team.coding.VERSION)
        else:
            control = run.ART.with_name(
                {
                    "v323": "local-v322",
                    "v324": "local-v324",
                    "v326": "local-v325",
                    "v326r1": "local-v325",
                    "v327": "local-v327", "v330":"local-v330",
                }[version]
            )
        for key in "Q" if version in ("v327", "v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5") else "GQ":
            name = "four-sdk-Q.json" if version in ("v330r2","v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5") else f"sdk-{key}.json"
            assert run.old.read(control / name)["submission_checked"]
    run.main()


if __name__ == "__main__":
    main()
