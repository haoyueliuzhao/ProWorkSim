"""Freeze a new evaluation window per D0 task. Never use labels from its repository."""

from inputs_v380 import ART, CACHE, OLD, PREV, read, fixed, digest
from retrieve_v379 import RULES, bind
from windows_v379 import windows, brief
from proworksim_coding.transfer_r2 import Ranker, StaticVectors
from proworksim_coding.analogues import descriptor, rank, display_on_change
from proworksim_coding import advice
from collections import defaultdict


def key(v):
    return v["iid"], v["arm"], v["window"]


def prepare(second=False):
    suffix = "-next" if second else ""
    catalog = read(OLD.parent / "local-v376/catalog.json")
    repo = {v["iid"]: v["repo"] for v in catalog["rows"]}
    prev = read(OLD / "queries.json") | read(OLD / "additional.json")
    labels = read(OLD / "relevance.json") | read(OLD / "extra-relevance.json")
    assert prev.keys() == labels.keys() and len(prev) == 120
    xs = windows(retrieval=True)
    lookup = {key(x): x for x in xs.values()}
    assert len(lookup) == len(xs)
    taken = {key(v) for v in prev.values()}
    if second:
        taken.update(key(v) for v in read(ART / "predictions.json").values())
    ids = set()
    selected = {}
    panel = {}
    for k, v in sorted(xs.items(), key=lambda kv: digest([3801 if second else 380, kv[0]])):
        if key(v) in taken or v["iid"] in ids:
            continue
        ids.add(v["iid"])
        q = ("Y" if second else "X") + f"{len(ids):02}"
        selected[key(v)] = q
        packet = brief(v["state"])
        packet["facts"] = [f for f in packet["facts"] if f != "independent_scopes"]
        if second and len(packet["links"]) == 8:
            from inputs_v379 import r
            import json

            folder = r.DATA / "runs/local-v377g2/generation" / v["arm"] / v["iid"]
            req = next(
                x["request"]
                for x in read(folder / "timeline.json")
                if x["event_type"] == "partner_decision" and x["source_event"] == v["window"]
            )
            raw = next(
                read(f.with_name("request.json"))
                for f in folder.glob("calls/OSA/*/response.json")
                if read(f)["id"] == req
            )
            packet["links"] = json.loads(raw["messages"][1]["content"])["routable"]
        panel[q] = packet
    assert len(panel) == 30
    fixed(CACHE / f"windows{suffix}.json", panel)
    cards = read(PREV / "libraries.json")["MA"]
    assert digest(cards) == read(OLD / "library-guards.json")["library"]
    bound = bind(cards, RULES)
    full = set(range(len(cards)))
    references = {}
    for name in sorted({repo[i] for i in ids}):
        references[name] = [
            (
                k,
                descriptor(lookup[key(v)]["state"]),
                set(labels[k]["yes"]),
                full - set(labels[k]["yes"]) - set(labels[k]["unknown"]),
            )
            for k, v in sorted(prev.items())
            if repo[v["iid"]] != name
        ]
    legacy = {v["id"]: i for i, v in enumerate(cards)}
    enc = StaticVectors("/data1/proworksim-zhuxinrui/local318/Q")
    engine = Ranker(bound, enc)
    h = defaultdict(list)
    seen = defaultdict(set)
    results = {}
    for v in xs.values():
        i, a, n = key(v)
        s = v["state"]
        ref = references[repo[i]]
        pred = {}
        for mode in ["cases", "frequency", "legacy", "hybrid"]:
            history = h[mode, i, a]
            if mode in ("cases", "frequency"):
                res = rank(bound, s, ref, history, mode)
                history.append((s["artifact"]["tree"], res["display"]))
            else:
                if mode == "legacy":
                    sel, meta = advice.transfer(
                        cards, [dict(kind=t, event=n) for t in s["triggers"]], history
                    )
                    prior = {k for e in history for k in e["experience_ids"]}
                    shown = [c["id"] for c in sel]
                    top = shown + [
                        x["id"]
                        for trigger in s["triggers"]
                        for x in sorted(
                            cards,
                            key=lambda c: advice.digest([c["action"], c["expected"], c["unless"]]),
                        )
                        if x["trigger"] == trigger and x["id"] not in prior and x["id"] not in shown
                    ]
                else:
                    sel, meta = engine.retrieve(s, history)
                    shown = [c["id"] for c in sel]
                    top = meta["matched_ids"]
                history.append(dict(experience_ids=shown, **meta))
                res = dict(top=[legacy[j] for j in top[:3]], display=[legacy[j] for j in shown])
            pred[mode] = res
        if second:
            free = rank(bound, s, ref, [], "cases")
            pred["unrestricted"] = free
            pred["state_change"] = display_on_change(free, s, seen[i, a])
        if key(v) in selected:
            q = selected[key(v)]
            results[q] = dict(
                iid=i,
                arm=a,
                window=n,
                repo=repo[i],
                n_reference=len(ref),
                sha=digest(panel[q]),
                predictions=pred,
            )
    fixed(ART / f"predictions{suffix}.json", results)
    print(len(results), len(references))


if __name__ == "__main__":
    import sys

    prepare("--next" in sys.argv)
