"""Full fresh Verified tasks. Public inputs only. Independent scoring in separate processes."""
# ruff: noqa: E402 -- bootstrap the isolated project interpreter.

from pathlib import Path
import sys
import os
import subprocess

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v340 import pilot, configure, read, write, digest, Local
from native_v339 import MODELS
from prepare_v344 import ART, PANEL
from proworksim_coding.actor import public_task
from proworksim_coding.graph_window import GraphWindow
from proworksim_coding.continuation import resume
from proworksim_coding.temporal import Timeline
from proworksim_coding.organization import PROMPT

PROTOCOL = ART / "protocol.json"
CONTROL = ROOT / "artifacts/local-v343/acceptance.json"


def prepare():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    checks = read(CONTROL)
    assert checks["sdk"] == ["S", "K", "O"] and checks["activation"] and checks["boundary"]
    selected = [r for r in read(ART / "controls.json") if r["ok"]]
    assert len(selected) == 8 and all(
        r["gold"] is True and r["empty"] is False and r["repo"] for r in selected
    )
    tasks = [r["instance_id"] for r in selected]
    for i in tasks:
        assert public_task(PANEL, i)["public_tests"]
    inputs = [
        HERE,
        PANEL,
        CONTROL,
        ART / "controls.json",
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
        ROOT / "tests/test_native_v343.py",
    ]
    inputs.extend(
        HERE.with_name(x + ".py")
        for x in (
            "prepare_v344",
            "check_v343",
            "native_v340",
            "native_v339",
            "queue_local_v326",
            "serve_local_v318",
            "submission_parser_v320",
            "score_verified25",
            "prepare_v335",
            "verified_test_integrity",
            "score_transport_local_v318",
            "native_v345",
            "measure_v344",
        )
    )
    jobs = [[iid, arm] for n, iid in enumerate(tasks) for arm in ("OSK", "SKO", "KOS")[n % 3]]
    write(
        PROTOCOL,
        dict(
            tasks=tasks,
            jobs=jobs,
            model=MODELS["Q"]["repo"],
            revision=MODELS["Q"]["revision"],
            seed=318,
            dtype="bfloat16",
            context=131072,
            thinking=True,
            team_tokens=5000000,
            worker_output=32768,
            osa_output=6144,
            api=False,
            experience=False,
            cn=False,
            attempts_per_cell=1,
            max_gpus=4,
            main=["S", "K", "O"],
            primary=[
                "official code",
                "correct delivery",
                "tokens per correct delivery",
                "active finish",
            ],
            policy=PROMPT,
            checkpoint="First accepted non-opening CHANGE per task with observed gap, before activation, >=250000 remaining. Select first four eligible distinct tasks in panel order, never by score.",
            files={str(p.relative_to(ROOT)): digest(p) for p in inputs},
        ),
    )


def run(plan, iid, arm, slot):
    task = public_task(PANEL, iid)
    control = next(r for r in read(ART / "controls.json") if r["instance_id"] == iid and r["ok"])
    task.update(repo=control["repo"], arm=arm, verification=True, unified=True)
    folder = pilot.WORK / "generation" / arm / iid
    t = Timeline(task)
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["team_tokens"],
        plan["model"],
        plan["seed"],
    )
    controller = GraphWindow(arm, folder)
    try:
        result = resume(t, None, [], model, folder, coordinator=controller)
        write(folder / "terminal.json", result)
        write(folder / "organization.json", controller.final(t))
    except Exception as err:
        if folder.exists():
            write(
                folder / "interruption.json",
                dict(
                    error=type(err).__name__,
                    detail=str(err)[:350],
                    tokens=model.used,
                    events=len(t.events),
                ),
            )
        raise


def operate(entry, profile, protocol, prepare_fn, run_fn):
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    configure(profile, entry)
    op, *args = sys.argv[1:]
    if op == "freeze":
        return prepare_fn()
    plan = read(protocol)
    for p, h in plan["files"].items():
        if digest(ROOT / p) != h:
            raise ValueError("source changed: " + p)
    if op == "launch":
        return pilot.launch()
    if op == "queue":
        raw = pilot.cards
        pilot.cards = lambda: raw()[: min(4, len(plan["jobs"]))]
        pilot.queue(plan)
        from measure_v344 import measure

        write(pilot.WORK / "metrics.json", measure(pilot.WORK))
        if profile == "v344" and not (pilot.WORK / "PAUSE").exists():
            pair = entry.with_name("native_v345.py")
            subprocess.run([sys.executable, str(pair), "freeze"], check=True)
            if (ROOT / "artifacts/local-v345/protocol.json").exists() and not (
                pilot.WORK / "PAUSE"
            ).exists():
                subprocess.run([sys.executable, str(pair), "launch"], check=True)
        return
    if op == "serve":
        import serve_local_v318

        return serve_local_v318.main(
            "Q", args[0], profile, args[1], "shared", kv_bytes=13 * 1024**3
        )
    if op in ("generate", "score") and args[:2] in plan["jobs"]:
        iid, arm, slot = args
        if op == "generate":
            return run_fn(plan, iid, arm, slot)
        from prepare_v335 import install_scorer

        return install_scorer().score(iid, arm, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    operate(HERE, "v344", PROTOCOL, prepare, run)
