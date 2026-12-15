"""Reconstruct decision provenance from recorded phases, never modify the original runs."""

from pathlib import Path
import json
import sys
from collections import Counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import ROOT, RUN, read
from proworksim import software_team_v325 as team


def classify(folder):
    state = read(folder / "state.json")
    rec = read(folder / "decision.json")
    trace = read(folder / "assessment.json")
    calls = read(folder / "phase-usage.json") if (folder / "phase-usage.json").exists() else []
    classified = team.finalize_decision(rec, trace, calls)
    projected = team.project_state(state)
    row = dict(
        task=folder.parents[2].name,
        step=rec["opportunity"],
        old=rec["status"],
        old_source=rec["disposition_source"],
        new=classified["status"],
        source=classified["disposition_source"],
        registered=state["organization_graph"]["members"],
        availability=projected["member_lifecycle"],
        candidates_before=len(state["candidates"]),
        candidates_after=len(projected["candidates"]),
        historical_calls=len(calls),
    )
    if trace[0]["phase"] == "no_feasible_change":

        def forbidden(*args):
            raise AssertionError("unexpected model call")

        policy = team.Strategy(True)
        proposal, now = policy.assess(state, forbidden)
        assert proposal["choice"] == "NO_FEASIBLE_CHANGE" and not now[0]["menu"]["available"]
        world = SimpleNamespace(control=lambda: {"version": state["organization_graph"]["version"]})
        out = team.finalize_decision(policy.apply(world, None, state, proposal), now, [])
        assert (
            out["status"] == classified["status"] and out["version_before"] == out["version_after"]
        )
        row.update(replay_calls=0, replay_status=out["status"])
    return row


def main():
    root = ROOT / "artifacts/local-v325"
    rows = [
        classify(p.parent)
        for p in sorted(
            (RUN / "generation/osa-local-v324/Q-D").glob("*/episode/decisions/*/state.json")
        )
    ]
    counts = Counter(r["new"] for r in rows)
    assert counts == dict(CHANGE=35, NO_FEASIBLE_CHANGE=3, INVALID=2)
    assert [r["step"] for r in rows if "replay_status" in r] == [68, 73, 78]
    for name in ["G", "Q", "B/sdk-Q", "C/sdk-Q", "D/sdk-Q"]:
        p = root / (("sdk-" + name if len(name) == 1 else name) + ".json")
        assert read(p)["submission_checked"]
    controls = read(ROOT / "artifacts/local-v326/qualified-controls.json")
    assert len(controls) == 16 and all(
        x["result"]["resolved"] == (x["control"] == "gold") for x in controls
    )
    summary = dict(
        counts=counts,
        rows=rows,
        model_calls=0,
        scope="Historical decisions reclassified. Only no-option states exercised through new Strategy. Other actions are not counterfactual predictions.",
    )
    (root / "replay.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(counts)


if __name__ == "__main__":
    main()
