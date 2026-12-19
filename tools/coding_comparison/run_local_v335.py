"""Isolated fresh S/K/I/D processes. Keep the shared v330r2 transport, not its task or decision policy."""

from pathlib import Path
import sys
import json
import os
import subprocess
from types import SimpleNamespace
from hashlib import sha256

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
ART = ROOT / "artifacts/local-v335"
WORK = Path("/data1/proworksim-zhuxinrui/local318/local-v335")
PLAN = ART / "protocol.json"
SDK = ART.with_name("coding-surface-v334")
ARMS = ("Q-S", "Q-K", "Q-I", "Q-D")


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def folder(seed):
    return (
        ROOT
        / "runs/coding-baselines-25-20261130/generation"
        / ("osa-local-v335" if seed == 318 else "osa-local-v335b")
    )


def verify():
    plan = read(PLAN)
    for path, h in plan["sources"].items():
        if digest(ROOT / path) != h:
            raise ValueError("Frozen source changed: " + path)
    return plan


def invoke(command, i, g, seed, slot):
    gen = folder(seed)
    env = dict(os.environ, TMPDIR=str(gen / "scratch"))
    for k in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "VIRTUAL_ENV"):
        env.pop(k, None)
    cmd = [
        "/usr/bin/python3",
        "tools/run_offline_scorer_v096.py",
        str(HERE),
        command,
        i,
        g,
        str(seed),
        str(slot),
    ]
    with (gen / "logs" / f"{command}-{g}-{i}.log").open("ab") as log:
        return subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=log, env=env).returncode


multi_observer = None  # Bound to the current team by the per-episode adapter.


def observer(trail, pk, seed, arm):
    # Both the base observer and v336 snapshot consume this process's own bound generation folder.
    parent = multi_observer(trail, pk, seed, arm)
    if arm != "D":
        return parent
    from run_local_v327 import capture
    from run_team_v315 import old

    return capture(parent, trail, seed, 5000000 - seed["tokens"], old)


def configure(replica, seed):
    import local_inference_v318 as local
    import local_tools_v320 as transport

    transport.install(local, replica, max_replicas=4)
    # This transport profile enables native S, a four-member roster, thinking,
    # pre-dispatch accounting, and serialized I/D opening. Session IDs are v335.
    local.VERSION = "local-v330r2"
    local.WORK = WORK
    local.SEED = seed
    local.ROUTES = {arm: ("Q" if arm in ("Q-I", "Q-D") else None, "Q") for arm in ARMS}
    local.configure("Q")
    import run_local_v318 as run
    import panel_v335 as panel
    from proworksim import software_team_v334 as team

    b = run.b
    old = run.old
    run.GEN = folder(seed)
    run.V = run.GEN.name
    run.ART = ART
    run.PLAN = PLAN
    run.entry = HERE
    run.TASKS = panel.TASKS if seed == 318 else panel.REPEAT
    run.ROWS = {
        x["instance_id"]: x for x in read(panel.PANEL)["rows"] if x["instance_id"] in run.TASKS
    }
    run.team = team
    b.BASE = ART
    b.scope = lambda i: panel.scope_map[i]
    b.packet = old.bind(b.r.packet, packet0=old.bind(old.packet, DEST=ART, INPUTS=ART / "inputs"))
    b.start_wire = lambda pk: team.start_wire(pk, b.scope(pk["task"]))
    b.multi_observer = old.bind(
        b.multi_observer,
        revised=team,
        r=SimpleNamespace(observer=old.bind(b.r.observer, scope=b.scope)),
    )
    b.observer = old.bind(observer, multi_observer=b.multi_observer)

    class Meter(local.Meter):
        def __init__(self, row, group, limit, root):
            super().__init__(row, group, limit, root)
            self.slot = f"{run.V.removeprefix('osa-')}:{group}:{row['instance_id']}"

    local.Meter = Meter
    return run


def freeze():
    import panel_v335 as panel

    run = configure(0, 318)
    rows = list(run.ROWS.values())
    assert len(rows) == 12 and len(set(x["repo"] for x in rows)) >= 8
    controls = [
        r
        for f in [ART / "controls.json", ART / "substitute/controls.json"]
        for r in read(f)
        if r["task"] in run.TASKS
    ]
    assert len(controls) == 24 and all(
        x["result"]["resolved"] is (x["control"] == "gold") for x in controls
    )
    assert {(x["task"], x["control"]) for x in controls} == {
        (i, a) for i in run.TASKS for a in ("gold", "empty")
    }
    for r in rows:
        pk = run.b.packet(r)
        assert pk["team_tokens"] == 5000000 and pk["task"] == r["instance_id"]
        assert run.local.estimate("Q", run.b.start_wire(pk)) < run.local.INPUT
    for case in [
        "pair",
        "four",
        "dynamic",
        "transfer",
        "review",
        "structure",
        "rollback",
        "correction",
        "lifecycle",
        "modified",
        "integrity",
    ]:
        assert read(SDK / f"{case}-sdk-Q.json")["submission_checked"]
    assert (
        read(SDK / "correction-correction.json")["order"]["stage"] == "original_failures_rechecked"
    )
    files = [
        HERE,
        panel.PANEL,
        ART / "controls.json",
        ART / "substitute/controls.json",
        *SDK.glob("*.json"),
        *(ART / "inputs" / f"{i}.json" for i in run.TASKS),
    ]
    files.extend(
        HERE.with_name(n + ".py")
        for n in (
            "panel_v335",
            "prepare_v335",
            "queue_v335",
            "check_v334",
            "run_local_v318",
            "local_inference_v318",
            "local_tools_v319",
            "local_tools_v320",
            "run_team_v315",
            "serve_local_v318",
            "native_single",
            "verified25_worker",
            "run_verified25",
            "score_windows_v314",
            "score_verified25",
            "verified_test_integrity",
            "score_transport_local_v318",
            "run_local_v327",
            "submission_parser_v320",
        )
    )
    files.extend(
        ROOT / "src/proworksim" / f"software_{n}.py"
        for n in (
            "team_v329",
            "team_v333r5",
            "team_v334",
            "evidence_v334",
            "coding_world",
            "repair_order",
            "repair_cycle",
            "repair_tools",
            "coding_policy",
            "coding_router",
            "coding_surface",
            "candidate_history",
            "coding_catalog",
            "work_scope",
            "assignment_policy",
            "assignment_contract",
            "sdk_resume_v203_3_4",
        )
    )
    plan = dict(
        version=run.V,
        rows=rows,
        arms=ARMS,
        primary=run.TASKS,
        secondary=panel.REPEAT,
        seeds=[318, 319],
        sensitivity_exclusion=panel.ASTRO,
        team_tokens=5000000,
        model=run.local.MODELS["Q"]["repo"],
        revision=run.local.MODELS["Q"]["revision"],
        thinking=True,
        bf16=True,
        context=run.local.WINDOW,
        max_input=run.local.INPUT,
        max_output=run.local.OUTPUT,
        temperature=1,
        top_p=1,
        transport=run.local.VERSION,
        interface=run.team.VERSION,
        scope=panel.scope_map,
        training=False,
        experience=False,
        endpoint="Code across all arms; official signed success among managed arms. Same seed I/D share one opening.",
        paired=["K-S", "I-K", "D-I", "D-S"],
        scope_limit="12 tasks, 4 second seeds. No retries for consumed calls. No branching in this protocol.",
        sources={str(p.relative_to(ROOT)): digest(p) for p in files},
    )
    run.old.freeze_file(PLAN, plan)
    print("FROZEN", len(rows), len(controls), plan["model"])


def score(iid, arm, seed, replica):
    import panel_v335 as panel
    import score_windows_v314 as scorer

    panel.source.install_scorer()
    gen = folder(seed)
    tasks = panel.TASKS if seed == 318 else panel.REPEAT

    def call(op, i, g):
        return invoke(op, i, g, seed, replica)

    rows = {r["instance_id"]: r for r in read(panel.PANEL)["rows"] if r["instance_id"] in tasks}
    sys.argv = sys.argv[:4]
    panel.old.bind(
        scorer.run,
        GEN=gen,
        V=gen.name,
        PLAN=panel.PANEL,
        TASKS=tasks,
        ROWS=rows,
        invoke=call,
        ARMS=ARMS,
    )()


def main():
    os.umask(0o077)
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        return freeze()
    plan = verify()
    if cmd == "probe":
        import check_thinking_v326 as probe

        run = configure(int(args[0]), 318)
        run.local.ROUTES["Q-A"] = (None, "Q")
        d = WORK / f"runtime-Q-{args[0]}" / "thinking-probe"
        d.mkdir()
        result = probe.trial(int(args[0]), d)
        run.local.dump(d / "result.json", result)
        assert result["enabled"] and result["observed"] and result["tool_ok"]
        return
    iid, arm, seed, replica = args
    seed = int(seed)
    replica = int(replica)
    assert seed in plan["seeds"] and iid in plan["primary" if seed == 318 else "secondary"]
    assert arm.removesuffix("-delivery") in ARMS and 0 <= replica < 4
    if cmd in ("score", "official"):
        return score(iid, arm, seed, replica)
    assert cmd == "worker" and arm in ARMS
    run = configure(replica, seed)
    if arm == "Q-S":
        import run_verified25

        # Keep the existing sandbox, allow a slow local model to finish before container expiry.
        native = run_verified25.docker

        def docker(*a, **kw):
            if a[0] == "run" and a[-1] == "7200" and "sleep" in a:
                a = (*a[:-1], "43200")
            return native(*a, **kw)

        run_verified25.docker = docker
    run.generate(iid, arm)


if __name__ == "__main__":
    main()
