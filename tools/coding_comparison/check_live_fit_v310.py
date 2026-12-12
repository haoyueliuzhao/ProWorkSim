"""Offline preflight. Recompute all offered menus and exercise the native SDK."""

from collections import Counter
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_adaptive_v309 as checks
import run_adaptive_v309 as r
from proworksim import software_live_fit_v310 as live


old = r.old
observer = old.bind(r.observer, policy=live)
ORG = SimpleNamespace(**{**vars(r.ORG), "workflow": live.workflow})
sdk = old.bind(
    checks.sdk,
    r=SimpleNamespace(**{**vars(r), "observer": observer}),
    m=SimpleNamespace(
        **{
            **vars(r.policy),
            "Strategy": live.Strategy,
            "Fit": live.Fit,
            "legal_menu": live.legal_menu,
        }
    ),
    ORG=ORG,
)


def menu_replay():
    counts = Counter()
    for folder in r.GEN.glob("OSA-Dynamic/*/episode/decisions/*"):
        if not (folder / "assessment.json").exists():
            continue
        state = old.read(folder / "state.json")
        choice = old.read(folder / "proposal.json")["choice"]
        packet, available, removed = live.legal_menu(state)
        assert set(packet["choices"]) == set(available)
        counts["assessed"] += 1
        counts["nonempty"] += bool(available)
        if choice in ("KEEP", "ABSTAIN"):
            continue
        counts["original_changes"] += 1
        if choice in available:
            counts["retained"] += 1
            continue
        ops = state["candidates"][choice]["operations"]
        counts[live.shadow_guard(state, ops) or removed[choice]] += 1
    assert counts["assessed"] == 129 and counts["original_changes"] == 79
    return counts


def control(w, rt, team, facts):
    assert isinstance(w, live.World) and team.world is w

    def state():
        return r.ORG.native.public_state(w, rt, facts, "O-DYNAMIC")

    def activate(kind):
        s = state()
        menu, products, _ = live.legal_menu(s)
        key = next(
            k
            for k, x in menu["choices"].items()
            if any(o["operation"] == kind for o in x["operations"])
        )
        d = r.ORG.choice_data(s, key, r.ORG.GAPS[2], r.ORG.TRIGGERS[0])
        d["product"] = products[key]
        result = team.apply(w, rt, s, d)
        assert result["status"] == "CHANGE"
        return result

    # Model a pre-existing blocked but unedited leaf, then actually undo the edge.
    t, u = "implementation", "public_check"
    m = w._task(t)["owner"]
    assert w.restored_probe(w._task(u)["owner"], u) is False
    with w.store.lock():
        w.state = w.store.load()
        w._task(t)["depends_on"].append(u)
        w._task(t)["dependency_revisions"][u] = w._task(u)["revision"]
        w.dynamic()["active_work"][m] = t
        w.store.save(w.state)
    activate("REMOVE_DEPENDENCY")
    assert u not in w._task(t)["depends_on"]
    assert not any(
        o["operation"] == "DEPEND" and o["task"] == t
        for c in live.legal_menu(state())[0]["choices"].values()
        for o in c["operations"]
    )
    result = activate("VERIFY")
    target = result["verification_targets"][0]
    assert {**target, "status": "assigned"} in team.project(target["reviewer"], {}, {})[
        "verification_targets"
    ]
    assert "verification_targets" not in team.project(target["recipient"], {}, {})


def check():
    counts = menu_replay()
    print(counts, flush=True)
    results = {}
    for third in ("none", "compatibility"):
        results[third] = sdk(live.DYNAMIC, third, control if third == "none" else None)
    return dict(sdk=results, replay=counts, api_calls=0)


if __name__ == "__main__":
    from run_live_fit_v310 import DEST, sources

    result = check()
    old.save(DEST / "checks.json", dict(**result, sources=sources()))
