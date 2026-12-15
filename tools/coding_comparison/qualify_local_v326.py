"""Replace an offline-environment failure before any model call, in public index order."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_local_v326 as first
from prepare_local_v326 import base, old, GEN, DEST, V, ARMS, scopes

ALT = "matplotlib__matplotlib-21568"
FAILED = "matplotlib__matplotlib-20488"
SPECS = {
    (ALT if t == FAILED else t): (
        ("spacing for a datetime", "datetime axis", "usetex", "regular date formatting")
        if t == FAILED
        else r
    )
    for t, r in first.SPECS.items()
}
TASKS = list(SPECS)
PANEL = DEST / "qualified.json"
scope_map = old.bind(scopes, SPECS=SPECS)()
RESERVE = DEST / "environment"
ALT_PANEL = RESERVE / "panel.json"


def qualify():
    if PANEL.exists():
        return
    if any(GEN.glob("Q-?/*/started.json")):
        raise ValueError("Already started")
    orig = old.read(first.PANEL)
    tests = old.read(DEST / "controls.json")
    assert [r["task"] for r in tests if r["result"]["resolved"] != (r["control"] == "gold")] == [
        FAILED
    ]
    old.bind(
        base.intake,
        GEN=GEN / "alternate",
        DEST=RESERVE,
        V=V,
        PANEL=ALT_PANEL,
        TASKS=[ALT],
        QUOTES=[SPECS[ALT][0]],
        STRATA=[SPECS[ALT][1]],
        ARMS=ARMS,
    )()
    old.bind(base.prev.controls, GEN=GEN, DEST=RESERVE, V=V, TASKS=[ALT], __file__=__file__)()
    controls = [r for r in tests if r["task"] != FAILED] + old.read(RESERVE / "controls.json")
    if any(
        not r["result"] or r["result"]["resolved"] != (r["control"] == "gold") for r in controls
    ):
        raise ValueError("Replacement control failed")
    (row,) = old.read(ALT_PANEL)["rows"]
    row["index"] = next(t["index"] for t in orig["rows"] if t["instance_id"] == FAILED)
    old.freeze_file(
        DEST / "inputs" / (ALT + ".json"), old.read(RESERVE / "inputs" / (ALT + ".json"))
    )
    old.freeze_file(DEST / "qualified-controls.json", controls)
    old.freeze_file(
        PANEL,
        dict(
            orig,
            pilot=TASKS,
            rows=[row if r["instance_id"] == FAILED else r for r in orig["rows"]],
            excluded={FAILED: "gold failed test_https_imread_smoketest in network=none"},
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["qualify"]:
        qualify()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        i, a = sys.argv[2:]
        assert i == ALT and a in ("gold", "empty")
        score(i, a, V, V, frozen_panel=ALT_PANEL)
