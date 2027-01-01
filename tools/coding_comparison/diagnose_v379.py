"""Diagnose misses. Additional 20 windows are held out by decision, not by task."""

from retrieve_v379 import *
from inputs_v379 import r
from windows_v379 import brief


def run():
    rows = windows(retrieval=True)
    old = read(ART / "queries.json")
    index = {(v["arm"], v["iid"], v["window"]): i for i, v in old.items()}
    extra = {}
    # One opening and some late windows can be unavailable. Use 20 distinct tasks.
    used = set()
    for key, v in sorted(rows.items()):
        x = (v["arm"], v["iid"], v["window"])
        if x in index or v["iid"] in used:
            continue
        used.add(v["iid"])
        q = f"H{len(extra) + 1:02}"
        index[x] = q
        extra[q] = brief(v["state"])
        if len(extra) == 20:
            break
    fixed(CACHE / "additional.json", extra)
    fixed(
        ART / "additional.json",
        {
            q: dict(arm=a, iid=i, window=n, sha=digest(extra[q]))
            for (a, i, n), q in index.items()
            if q in extra
        },
    )
    base = read(PREV / "libraries.json")["MA"]
    cards = bind(base, RULES)
    ix = {v["id"]: i for i, v in enumerate(cards)}
    enc = StaticVectors("/data1/proworksim-zhuxinrui/local318/Q")
    engines = {"hybrid": Ranker(cards, enc), "context": Ranker(cards, enc, contextual=True)}
    history = defaultdict(list)
    out = {}
    first = read(ART / "predictions.json")["predictions"]
    missed = Counter()
    for v in rows.values():
        a, i, n, s = v["arm"], v["iid"], v["window"], v["state"]
        q = index.get((a, i, n))
        pred = {}
        for mode in ["legacy", *engines]:
            h = history[mode, a, i]
            prev = {item for e in h for item in e["experience_ids"]}
            if mode == "legacy":
                sel, meta = advice.transfer(base, [dict(kind=k, event=n) for k in s["triggers"]], h)
                shown = [x["id"] for x in sel]
                top = shown + [
                    x["id"]
                    for k in s["triggers"]
                    for x in sorted(
                        base, key=lambda c: advice.digest([c["action"], c["expected"], c["unless"]])
                    )
                    if x["trigger"] == k and x["id"] not in prev and x["id"] not in shown
                ]
            else:
                data = s
                if (
                    mode == "context"
                    and s["recent"]["A"]["status"] == "new_result"
                    and s["recent"]["A"]["edits"]
                ):
                    data = dict(s, facts=s["facts"] + ["fresh_owner_edit"])
                sel, meta = engines[mode].retrieve(data, h)
                shown = [x["id"] for x in sel]
                top = meta["matched_ids"]
            h.append(dict(experience_ids=shown, **meta))
            if not q:
                continue
            pred[mode] = dict(top=[ix[k] for k in top[:3]], display=[ix[k] for k in shown])
            if mode != "context" and q in first:
                assert all(pred[mode][k] == first[q][mode][k] for k in pred[mode])
            if mode == "hybrid" and q in first:
                for j in labels[q]["yes"]:
                    c = cards[j]
                    if c["operation"] not in s["tools"]:
                        why = "operation"
                    elif not set(c["requires"]) <= set(s["facts"]):
                        why = "prerequisite"
                    elif c["trigger"] not in s["triggers"]:
                        why = "trigger"
                    elif c["id"] in prev:
                        why = "already_shown"
                    elif c["id"] not in top[:3]:
                        why = "rank"
                    else:
                        why = "hit"
                    missed[why] += 1
        if q:
            out[q] = pred
    fixed(ART / "additional-predictions.json", dict(attribution=dict(missed), rows=out))
    print(missed)


if __name__ == "__main__":
    labels = read(ART / "relevance.json")
    run()
