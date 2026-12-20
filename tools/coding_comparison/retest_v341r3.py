"""One autonomous continuation per B8 arm with common evidence and handoff fixes."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from pair_v341 import boundary, dispatch, read, digest, write
from retest_v341r2 import PROTOCOL as PREVIOUS

ART = ROOT / "artifacts/local-v341r3"
PROTOCOL = ART / "protocol.json"


def prepare():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    old = read(PREVIOUS)
    controls = read(ART / "sdk.json")
    assert controls["scripted"] and controls["model_calls"] == 0
    assert set(controls["results"]) == {"runner", "probe", "claim"}
    assert all(r["presented"] for r in controls["results"].values())
    t, left, _, _, identity = boundary("B8")
    assert old["point"] == "B8" and identity == old["identity"]
    assert left - old["decision_charged_once"] == old["remaining_each"]
    assert t.task["public_tests"] and old["attempts_per_arm"] == 1
    inputs = [ROOT / p for p in old["files"]] + [
        HERE,
        PREVIOUS,
        ART / "sdk.json",
        HERE.with_name("check_v341r3.py"),
        ROOT / "src/proworksim_coding/evidence.py",
    ]
    files = {str(p.relative_to(ROOT)): digest(p) for p in inputs}
    plan = dict(
        old,
        run="local-v341r3a",
        files=files,
        changes=[p for p, h in files.items() if old["files"].get(p) != h],
        public_launcher=t.task["public_tests"],
        scope="Two autonomous B8 continuations. Same opening, previous organization decision and seed. Both receive the same evidence and feedback mechanism. No extra attempts.",
        outcomes=[
            "launcher and local patch visibility",
            "actual use and confirmed scope",
            "counterexample reported and presented before export",
            "candidate revision and retest",
            "official score and usage",
        ],
    )
    write(PROTOCOL, plan)


if __name__ == "__main__":
    dispatch(HERE, "v341r3a", PROTOCOL, prepare)
