"""Post-hoc reachability of scoped triggers on non-source G3 D0 tasks. No simulated gains."""

from collections import Counter
from pathlib import Path
import csv, sys, json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from curate_v375 import ART, r, store, SCOPES, fixed
from proworksim_coding import advice


def windows():
    sources = {Path(x["run"]).name for x in r.read(ART / "packets/index.json").values()}
    with (ART.parent / "local-v372/G3-pause/scores.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["arm"] != "D0" or row["task"] in sources:
                continue
            d = r.DATA / "runs/local-v372g3/generation" / ("D0-" + row["seed"]) / row["task"]
            ev = r.read(d / "timeline.json")
            requests = {}
            for p in d.glob("calls/OSA/*/response.json"):
                requests[r.read(p)["id"]] = json.loads(
                    r.read(p.with_name("request.json"))["messages"][1]["content"]
                )
            seq = []
            for e in ev:
                if e["event_type"] != "partner_decision" or e["attempt"] != 1:
                    continue
                state = requests[e["request"]]
                assert not state.get("experience")
                facts = advice.conditions(
                    state, ev[: e["source_event"] - 1], state["progress_view"]["source_key"]
                )
                assert {k: sorted(v) for k, v in facts.items()} == state["progress_view"]["gaps"]
                seq.append(facts)
            yield row["task"], row["seed"], seq


def replay():
    raw = list(windows())
    assert raw
    counts = Counter()
    for _, _, seq in raw:
        for facts in seq:
            counts.update(facts.keys())
    totals = dict(
        tasks=len(set(i for i, _, _ in raw)),
        runs=len(raw),
        windows=sum(len(s) for _, _, s in raw),
        gaps={k: counts[k] for k in sorted(SCOPES)},
    )
    fixed(ART / "opportunities.json", totals)
    print(totals)
    for tag in ("E0", "E1"):
        path = ART / f"{tag}-reviewed.json"
        if not path.exists():
            continue
        bundle = r.read(path)
        revs = {x["id"]: x for x in bundle["revisions"]}
        library = [
            dict(x, scope=revs[x["id"]]["condition"], trigger_score=revs[x["id"]]["precision"])
            for x in store.project(bundle["book"], "G2-G3")
        ]
        hits = Counter()
        displayed = Counter()
        types = set()
        for iid, seed, seq in raw:
            history = []
            for facts in seq:
                cards, meta = advice.select(library, facts, history)
                hits.update(meta["matched_ids"])
                displayed.update(x["id"] for x in cards)
                types.update(x["trigger"] for x in cards)
                history.append(dict(meta, experience_ids=[x["id"] for x in cards]))
        fixed(
            ART / f"{tag}-reachability.json",
            dict(
                **totals,
                simulated=True,
                retrieved_types=sorted(types),
                matched=hits,
                selected=displayed,
                unmatched=sorted(set(revs) - hits.keys()),
                not_selected=sorted(set(revs) - displayed.keys()),
            ),
        )


if __name__ == "__main__":
    replay()
