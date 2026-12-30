"""Score-free readiness and transfer screening. No launch or inference path."""

from collections import Counter, defaultdict
from pathlib import Path
import sys, json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from collaboration_v375 import folder, read, label, PLAN, r, fixed
from curate_v375 import ART, store
from proworksim_coding import advice
from pro_v374 import TASKS


def eligibility():
    # Reconstruct exact D0 opportunities, never selecting sources using future task scores.
    for iid, arm in read(PLAN / "protocol.json")["jobs"]:
        if not arm.startswith("D-"):
            continue
        d = folder(iid, arm)
        t = read(d / "timeline.json")
        requests = {}
        for path in d.glob("calls/OSA/*/response.json"):
            requests[read(path)["id"]] = json.loads(
                read(path.with_name("request.json"))["messages"][1]["content"]
            )
        seq = []
        for e in t:
            if e["event_type"] != "partner_decision" or e["attempt"] != 1:
                continue
            state = requests[e["request"]]
            assert not state.get("experience")
            facts = advice.conditions(
                state, t[: e["source_event"] - 1], state["progress_view"]["source_key"]
            )
            assert {k: sorted(v) for k, v in facts.items()} == state["progress_view"]["gaps"]
            seq.append(facts)
        yield "Pro" if iid.startswith("instance") else "Verified", seq


def preflight():
    base = ART / "transfer"
    pilot = read(base / "pilot.json")
    assert r.digest(base / "targets.json") == pilot["initial"]
    original = read(PLAN / "protocol.json")
    candidates = {i: x for f in base.rglob("pro-*.json") for i, x in read(f).items()}
    assert len(set(pilot["retained"]) | {x["target"] for x in pilot["rows"]}) == 30
    selected = []
    for x in pilot["rows"]:
        iid = x["target"]
        assert (
            iid not in original["pro"]
            and r.digest(TASKS / iid / "instruction.md") == x["task_digest"]
        )
        row = candidates[iid]
        assert row["ok"] and row["gold"] and not row["empty"] and row["target"] > 0
        selected.append(
            dict(
                task=label(iid),
                level=x["level"],
                targets=row["target"],
                regressions=row["regression"],
            )
        )
    windows = list(eligibility())
    summary = {}
    props = read(ART / "proposals.json")
    blind = {i: v for f in (ART / "blind").glob("review-*.json") for i, v in read(f).items()}
    for tag in ["E0", "E1"]:
        packet = read(ART / (tag + "-reviewed.json"))
        meta = {x["id"]: x for x in packet["revisions"]}
        lib = [
            dict(c, scope=meta[c["id"]]["condition"], trigger_score=meta[c["id"]]["precision"])
            for c in store.project(packet["book"], "G2-G3")
        ]
        counts = defaultdict(Counter)
        for benchmark, seq in windows:
            prior = []
            c = counts[benchmark]
            c["runs"] += 1
            for facts in seq:
                cards, info = advice.select(lib, facts, prior)
                prior.append(dict(info, experience_ids=[x["id"] for x in cards]))
                c.update(windows=1, matched=bool(info["matched_ids"]), would_show=bool(cards))
                c.update(meta[x["id"]]["packet"] for x in cards)
            c["runs_with_display"] += any(p["experience_ids"] for p in prior)
        reviewed = [(x, blind[i]) for i, x in props.items() if x["policy"] == tag]
        summary[tag] = dict(
            grade=packet["metrics"],
            trigger_counts=Counter(x["card"]["trigger"] for x, _ in reviewed),
            factual_and_nonzero={
                k: sum(b["factual"] and b[k] > 0 for _, b in reviewed)
                for k in ["actionable", "scope", "novel", "precision"]
            },
            reviewed_to_source={i: e["packet"] for i, e in meta.items()},
            replay=counts,
        )
    fixed(
        base / "readiness.json",
        dict(
            online_started=False,
            matched_sources=pilot["sources"],
            environment_controls=selected,
            status="offline_only; not activated; inspect duplicate scopes and timing before use",
            development_replay=summary,
        ),
    )
    print(selected)
    for k, v in summary.items():
        print(k, dict(v["replay"]))


if __name__ == "__main__":
    preflight()
