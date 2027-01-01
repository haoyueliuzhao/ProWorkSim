"""Quarantined developmental replay only; never activate candidate cards."""

from inputs_v381 import ART, CACHE, read, fixed
from recall_v381 import replay
from metrics_v381 import summarize
from eval_v380 import agreement
from collections import Counter
import sys


def prepare():
    src = read(ART / "evaluated.json")
    records = src["records"]
    pool = read(CACHE / "confirmation.json")
    sources = read(ART / "source.json")["cases"]
    eligible = {
        k: c
        for k, c in src["cards"].items()
        if records[k]["arm"] == "9B" and records[k]["group"] != "regression"
    }
    book = {}
    manifest = {}
    for i, (key, c) in enumerate(sorted(eligible.items())):
        assert all(x["iid"] not in sources[records[key]["window"]]["source"] for x in pool)
        book[str(i)] = {
            x: c[x] for x in ["action", "requires", "expected", "unless", "risk", "operation"]
        }
        manifest[str(i)] = key
    if not book:
        return print("no eligible candidates")
    # Do not use the 51-card labels as if they applied to an unrelated library.
    cards = [dict(eligible[key], id=key) for key in manifest.values()]
    fixed(CACHE / "shadow-cards.json", book)
    fixed(
        ART / "shadow.json",
        dict(mode="offline only", manifest=manifest, predictions=replay(pool, cards, [])),
    )
    print(len(book))


def report():
    raw = read(ART / "shadow.json")
    a, b = [read(CACHE / f"shadow-{v}.json") for v in "ab"]
    assert a.keys() == b.keys() == raw["predictions"].keys()
    assert all(
        set(row["yes"] + row["unknown"]) <= set(range(len(raw["manifest"])))
        for data in [a, b]
        for row in data.values()
    )
    labels = {q: agreement(a[q], b[q]) for q in a}
    metrics = {m: summarize(raw["predictions"], labels, m) for m in ["legacy", "bm25", "hybrid"]}
    fixed(ART / "shadow-metrics.json", dict(results=metrics, labels=labels, a=a, b=b))
    for k, v in metrics.items():
        print(k, v["counts"])


if __name__ == "__main__":
    {"prepare": prepare, "report": report}[sys.argv[1]]()
