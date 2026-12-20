"""Matched-seed replay of B8 after the terminal and version-handling fixes."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from pair_v341 import boundary, dispatch, read, digest, write
from repeat_v341 import PROTOCOL as PREVIOUS

ART = ROOT / "artifacts/local-v341r2"
PROTOCOL = ART / "protocol.json"


def prepare():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    old = read(PREVIOUS)
    control = ART / "controls.json"
    c = read(control)
    assert len(c["scripts"]) == 3 and all(
        x["body_matches"] and x["exit_code"] is not None and (x["exit_code"] == 0 or x["error"])
        for x in c["scripts"]
    )
    assert c["positive"] and c["failed_write_skips_run"] and c["untrusted_version_isolated"]
    t, left, states, mail, identity = boundary("B8")
    assert identity == old["identity"] and old["point"] == "B8"
    assert left - old["decision_charged_once"] == old["remaining_each"]
    inputs = [ROOT / p for p in old["files"]]
    inputs.extend([HERE, PREVIOUS, control, HERE.with_name("control_v341r2.py")])
    files = {str(p.relative_to(ROOT)): digest(p) for p in inputs}
    keep = {
        k: old[k]
        for k in (
            "point",
            "operation",
            "intervention",
            "order",
            "identity",
            "model",
            "revision",
            "seed",
            "jobs",
            "prefix_tokens",
            "decision_charged_once",
            "remaining_each",
            "base_tools",
            "attempts_per_arm",
        )
    }
    write(
        PROTOCOL,
        dict(
            keep,
            files=files,
            changes=[p for p, h in files.items() if old["files"].get(p) != h],
            scope="Two B8 worker continuations after native terminal script and share version fixes. Keep prior seed and OSA decision. No resampling on failure.",
            outcomes=[
                "script creation and execution vs setup error",
                "reply and version handling",
                "feedback before export",
                "final tree and official score",
                "usage",
            ],
        ),
    )


if __name__ == "__main__":
    dispatch(HERE, "v341r2", PROTOCOL, prepare)
