"""Re-render historical endgame requests and prefix-only test evidence. No model."""

from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace
from native_v365 import r
from proworksim_coding import pool, stage_prompt as stages, runtime_contract as runtime


def replay():
    counts = Counter()
    for d in (r.DATA / "runs/local-v365/generation/D").iterdir():
        events = r.read(d / "timeline.json")
        for p in d.glob("calls/A/*/request.json"):
            w = r.read(p)
            if not w.get("tools"):
                continue
            h, c, b, g = w["messages"][-1]["content"].split("\n", 3)
            state = json.loads(b)
            if pool.INDEPENDENT in g:
                continue
            phase = state["coordination"].get("delivery_phase")
            assert phase in ("owner_review", "last_opportunity")
            cap = state["capabilities"]
            for targeted in (True, False):
                route = dict(
                    context="\n".join(
                        (h, c, b, "AS:P1 [issue] Repair." if targeted else pool.OWNER)
                    ),
                    direct=cap["recipients"],
                    reply_authors=cap["replies"],
                    reply_ids=list(cap["replies"]),
                    available_artifacts=cap["apply_artifact"],
                    aligned=True,
                    team_review=True,
                    persistent_role=pool.INDEPENDENT
                    + " You own implementation, integration, verification and submission. Peer review is optional.",
                    final_choice=phase == "last_opportunity",
                )
                w["messages"][-1]["content"] = runtime.bind_surface(route, w["tools"], None)
                runtime.check_surface(w)
                assert w["messages"][-1]["content"].split("\n", 3)[-1].count(pool.INDEPENDENT) == 1
                counts["D1" if targeted else "D0"] += 1
        if d.name.endswith("-15599"):
            for n in (229, 528):
                tree = events[n - 1]["project_version"]
                for current in (tree, "different"):
                    t = SimpleNamespace(
                        events=events[:n],
                        current={"A": current},
                        task={"base_tree": "original", "targeted": True},
                        last_action={"A": 1},
                        package={"A": "P1"},
                    )
                    state = {"assignment": {"objective": "Repair the issue."}}
                    guide = stages.project(t, "A", state, pool.OWNER, False, pool.INDEPENDENT)
                    key = "failed_here" if current == tree else "earlier_failures"
                    assert n in [x["event"] for x in state["check_scope"][key]]
                    assert stages.STAGES["repair"] in guide
                    counts[key] += 1
    assert counts["D0"] == counts["D1"] == 14
    print(counts)
    r.write(
        r.CODE / "artifacts/local-v366/replay.json",
        dict(
            counts,
            model_calls=0,
            source="v365 A final wire + 15599 public prefixes 229/528; changed tree control is synthetic",
        ),
    )


if __name__ == "__main__":
    replay()
