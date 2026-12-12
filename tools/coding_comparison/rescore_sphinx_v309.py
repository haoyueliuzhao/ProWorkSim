"""Isolate an added fixture colliding with the grader, without editing any prediction.

Run via tools/run_offline_scorer_v096.py. A fresh process per slot isolates
the official harness working directory. Original results stay immutable.
"""

from pathlib import Path
import hashlib
import json
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_verified25 as grader

TASK = "sphinx-doc__sphinx-8595"
GEN = "osa-adaptive-v309"
REV = GEN + "-fixture-r2"
ARMS = ("K", "OSA-Initial", "OSA-Dynamic")
DEST = grader.ROOT / "artifacts" / GEN
SCORES = grader.RUN / "scores" / REV
FIXTURE = "tests/roots/test-ext-autodoc/target/empty_all.py"
original = grader.make_test_spec


def spec_with_isolation(row):
    spec = original(row)
    script = spec.eval_script_list
    indices = [i for i, s in enumerate(script) if s.startswith("git apply -v -")]
    if (
        row["instance_id"] != TASK
        or len(indices) != 1
        or f"--- /dev/null\n+++ b/{FIXTURE}\n" not in row["test_patch"]
    ):
        raise ValueError("Unexpected official test inputs")
    # The default git checkout cannot restore files absent at the base commit.
    # The frozen literal is only used in disposable, no-network test containers.
    script.insert(
        indices[0],
        f"""if test -e {FIXTURE}; then
    test -f {FIXTURE} && test ! -L {FIXTURE} || exit 92
    slot=$(mktemp -d) || exit 93
    mv -- {FIXTURE} "$slot/candidate-fixture.py" || exit 94
    echo V309_ISOLATED_COLLISION
fi""",
    )
    return spec


def load(path):
    return json.loads(path.read_bytes())


def locked(arm):
    base = grader.RUN / "generation" / GEN
    src = base / arm / TASK
    endpoints = load(src / "endpoints.json")
    prediction = (src / "locked.patch").read_bytes()
    digest = hashlib.sha256(prediction).hexdigest()
    for key, name in (("code", arm), ("delivery", arm + "-delivery")):
        item = endpoints[key]
        data = load(base / name / TASK / "prediction.json")
        if (
            item["status"] != "technical_unknown"
            or digest != item["patch"]
            or data["model_patch"].encode() != prediction
            or data["instance_id"] != TASK
        ):
            raise ValueError("Candidate changed or the two endpoints differ")
    if f"--- /dev/null\n+++ b/{FIXTURE}\n".encode() not in prediction:
        raise ValueError("Expected a newly created test fixture")
    return digest


def receipt(name):
    root = SCORES / name / TASK
    (report,) = (root / "logs/run_evaluation").glob("*/*/*/report.json")
    raw = load(report)[TASK]
    value = load(root / "score.json")["resolved"]
    out = report.with_name("test_output.txt").read_bytes()
    isolated = b"\nV309_ISOLATED_COLLISION\n" in out
    if (
        isolated != (name in ARMS)
        or type(value) is not bool
        or raw.get("resolved") != value
        or raw.get("infra_failure")
        or not raw["patch_successfully_applied"]
    ):
        raise ValueError(f"Invalid score or collision guard for {name}")
    return dict(
        resolved=value,
        fixture_isolated=isolated,
        report=str(report.relative_to(grader.ROOT)),
        report_sha256=hashlib.sha256(report.read_bytes()).hexdigest(),
        output_sha256=hashlib.sha256(out).hexdigest(),
        tests=raw.get("tests_status"),
    )


def main(name):
    controls = {"gold": True, "empty": False}
    if name not in (*controls, *ARMS, "collect"):
        raise ValueError(name)
    if name not in controls:
        for c, expected in controls.items():
            if receipt(c)["resolved"] is not expected:
                raise ValueError(f"Control failed: {c}")
    if name == "collect":
        result = dict(
            task=TASK,
            revision=REV,
            controls={c: receipt(c) for c in controls},
            candidates={
                a: dict(patch=locked(a), endpoints=["code", "delivery"], **receipt(a)) for a in ARMS
            },
        )
        with (DEST / "fixture-rescore.json").open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
        return
    if name in ARMS:
        locked(name)
    with patch.object(grader, "make_test_spec", spec_with_isolation):
        grader.score(TASK, name, REV, GEN, frozen_panel=DEST / "protocol.json")
    print(name, receipt(name)["resolved"])


if __name__ == "__main__":
    main(sys.argv[1])
