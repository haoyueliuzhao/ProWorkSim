"""Fresh worker draws at the original B8 boundary after reply and receipt corrections."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from pair_v341 import boundary, dispatch, read, digest, write, PROTOCOL as ORIGINAL

ART = ROOT / "artifacts/local-v341r1"
PROTOCOL = ART / "protocol.json"


def prepare():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    old = read(ORIGINAL)
    control = ORIGINAL.parent / "post-run-control.json"
    checks = read(control)
    t, left, states, mail, identity = boundary("B8")
    assert old["identity"] == identity and old["point"] == "B8" and old["operation"] == "return_B"
    assert old["remaining_each"] == left - old["decision_charged_once"]
    assert (
        checks["correct_reply_queued"]
        and checks["redirected_patch_matched"]
        and checks["misdirected_reply_rejected"]
    )
    assert "F6" not in t.routing("B")["context"] and t.messages["F6"]["seen"] is None
    inputs = [
        ROOT / p
        for p in old["files"]
        if not p.startswith("runs/") or p.startswith("runs/v340-checkpoints/B8/")
    ]
    inputs.extend([HERE, ORIGINAL, control, ROOT / "src/proworksim_coding/application.py"])
    files = {str(p.relative_to(ROOT)): digest(p) for p in inputs}
    write(
        PROTOCOL,
        dict(
            old,
            seed=319,
            previous_seed=old["seed"],
            attempts_per_arm=1,
            files=files,
            changes=[p for p, v in files.items() if old["files"].get(p) != v],
            scope="new sampling of both workers only; original OSA decision fixed. Equal inherited budget offsets, no new decision charge.",
            outcomes=[
                "F6 absent from current organization and reply options",
                "misdirected reply attempts and deliveries",
                "application recognized online vs verified receipts",
                "feedback timing and evidence",
                "official score and token cost",
            ],
        ),
    )


if __name__ == "__main__":
    dispatch(HERE, "v341r1", PROTOCOL, prepare)
