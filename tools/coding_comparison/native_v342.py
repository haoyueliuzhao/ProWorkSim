"""Public verification pilot on B8. One continuation per cell, no grader inputs."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from pair_v341 import boundary, dispatch, read, digest, write
from retest_v341r3 import PROTOCOL as PREVIOUS

ART = ROOT / "artifacts/local-v342"
PROTOCOL = ART / "protocol.json"


def prepare():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    old = read(PREVIOUS)
    control = read(ART / "control.json")
    t, left, _, _, identity = boundary("B8")
    assert identity == old["identity"] == control["identity"]
    assert (
        control["check"]["reference"]["status"] == "passed"
        and control["check"]["status"] == "failed"
    )
    assert left == 5000000 - old["prefix_tokens"]
    inputs = [ROOT / p for p in old["files"]] + [
        HERE,
        PREVIOUS,
        ART / "control.json",
        ART / "replay.json",
        HERE.with_name("replay_v342.py"),
        HERE.with_name("check_v342.py"),
        ROOT / "tests/test_native_v342.py",
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
    ]
    files = {str(p.relative_to(ROOT)): digest(p) for p in inputs}
    conditions = {k: dict(automatic=k in "BD", dynamic=k in "CD") for k in "ABCD"}
    write(
        PROTOCOL,
        dict(
            point="B8",
            identity=identity,
            run="local-v342",
            seed=old["seed"],
            model=old["model"],
            revision=old["revision"],
            prefix_tokens=old["prefix_tokens"],
            remaining_each=left,
            attempts_per_arm=1,
            conditions=conditions,
            jobs=[[t.task["instance_id"], k] for k in "ACBD"],
            order=[],
            files=files,
            public_launcher=t.task["public_tests"],
            scope="Exploratory 2x2 on one previously studied checkpoint. All arms: public target search, direct paired execution, overlap independent work. No extra sampling. No replay of earlier OSA decision. Local OSA calls charged within C and D.",
            outcomes=[
                "official code and delivery",
                "total usage including live OSA",
                "observable attempts, tested versions and baseline comparisons",
                "automatic visibility, explicit feedback and new edits",
                "organization changes and execution",
            ],
        ),
    )


if __name__ == "__main__":
    dispatch(HERE, "v342", PROTOCOL, prepare)
