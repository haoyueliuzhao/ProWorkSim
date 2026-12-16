"""v328.2: full KEEP/CHANGE continuations with the v328.1 evidence interface."""

import os
from pathlib import Path
import sys
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_local_v328 as pilot
from run_local_v328 import read, local, tools, ROOT, ROWS, ARMS, digest

ORIGINAL = pilot.ART
PROFILE = ORIGINAL.with_name("local-v328r1")
VERSION = "v328r2"
ART = ORIGINAL.with_name("local-" + VERSION)
WORK = ROOT / "runs" / ART.name


def select():
    pilot.V = "osa-local-" + VERSION
    pilot.ART = ART
    pilot.WORK = WORK
    pilot.GEN = pilot.GEN.with_name(pilot.V)
    pilot.PLAN = ART / "protocol.json"
    pilot.FROZEN = ART / "preregistration.json"


def specification():
    plan = pilot.configuration(sdk_art=ORIGINAL)
    previous = read(ORIGINAL / "preregistration.json")
    assert plan["sites"] == previous["sites"] and plan["rows"] == previous["rows"]
    # These identities come from the already completed six CPU restores. Each
    # live arm compares its own pre-activation state to the matching digest.
    plan["restore_controls"] = previous["restore_controls"]
    for name in (
        "team_tokens",
        "temperature",
        "top_p",
        "seed",
        "max_input",
        "max_output",
        "context",
        "thinking",
        "mode",
        "models",
    ):
        assert plan[name] == previous[name]
    assert read(PROFILE / "sdk-Q.json")["submission_checked"]
    assert read(PROFILE / "feedback/hint.json")["seen_in_next_input"]
    engine = ROOT / "src/proworksim/software_team_v328_1.py"
    assert digest(engine) == read(PROFILE / "plan.json")["sources"][engine.name]
    plan["sources"].update(
        {
            str(f.relative_to(ROOT)): digest(f)
            for f in (
                Path(__file__),
                engine,
                ORIGINAL / "preregistration.json",
                PROFILE / "sdk-Q.json",
                PROFILE / "feedback/hint.json",
                PROFILE / "plan.json",
                Path(__file__).with_name("monitor_local_v323.py"),
            )
        }
    )
    plan.update(
        design="v328.2. Each original checkpoint has KEEP and the identical one-time CHANGE. Both use the v328.1 worker interface; no new OSA decisions, training, external inference or experience.",
        comparison="All three pairs, including unchanged outcomes and unfinished cases. Compare code, correct delivery, subsequent tests and actual incremental tokens. Historical v328 outcomes are separate observations.",
        restore_reference="v328 previously verified two-arm controls; check again before first worker inference",
        scoring="Inherit controls and isolated official scoring. Bootstrap scorer with clean Python environment.",
    )
    return plan


def main():
    os.umask(0o077)
    select()
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        ART.mkdir(exist_ok=True)
        WORK.mkdir(exist_ok=True)
        pilot.prepare(None, specification())
        (pilot.GEN / "scratch").mkdir(exist_ok=True)
        return
    spec = read(pilot.FROZEN)
    if not spec or spec != specification():
        raise ValueError("Frozen run changed")
    if cmd == "verify":
        return
    if cmd == "test-launch":
        from batch_local_v318 import launch_env

        subprocess.run(
            ["/usr/bin/python3", "tools/run_offline_scorer_v096.py", str(Path(__file__)), "verify"],
            env=launch_env(pilot.GEN / "scratch"),
            cwd=ROOT,
            check=True,
        )
        print("Nested scorer bootstrap OK")
        return
    if cmd == "setup":
        return pilot.setup(int(args[0]))
    deployed = read(pilot.PLAN)
    if any(deployed[k] != v for k, v in spec.items()):
        raise ValueError("Unbound deployment")
    if cmd in ("score", "official"):
        return pilot.score(__file__)
    task, arm = args
    if cmd != "worker" or task not in ROWS or arm not in ARMS:
        raise ValueError(sys.argv)
    tools.install(local, deployed["task_replica"][task], max_replicas=4)
    local.VERSION = ART.name
    local.WORK = WORK
    local.ROUTES = {a: (None, "Q") for a in ARMS}
    local.configure("Q")
    pilot.run(task, arm, None, revised=True)


if __name__ == "__main__":
    main()
