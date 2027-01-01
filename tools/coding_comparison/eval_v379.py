"""Score sealed predictions only. Unknown never earns credit and never counts as a definite error."""

from inputs_v379 import ART, CACHE, read, fixed, PREV
from collections import Counter
from statistics import mean


def ratio(x, y):
    return x / y if y else None


def score(extra=False):
    labels = {}
    for j in range(3):
        x = read(CACHE / f"labels-{j}.json")
        assert not labels.keys() & x.keys()
        labels.update(x)
    pred = read(ART / "predictions.json")["predictions"]
    sample = read(ART / "queries.json")
    if extra:
        new = read(CACHE / "labels-extra.json")
        extra_keys = read(ART / "additional.json")
        assert new.keys() == extra_keys.keys() and len(new) == 20
        fixed(ART / "extra-relevance.json", new)
        labels.update(new)
        pred = read(ART / "additional-predictions.json")["rows"]
        sample = {q: dict(stratum="original" if q in sample else "additional") for q in pred}
    assert pred.keys() == sample.keys() == labels.keys()
    cards = read(PREV / "libraries.json")["MA"]
    for row in labels.values():
        a, b = row["yes"], row["unknown"]
        assert set(a + b) <= set(range(len(cards))) and len(a + b) == len(set(a + b))
    if not extra:
        fixed(ART / "relevance.json", labels)
    results = {}
    for method in ("legacy", "hybrid", "context") if extra else ("legacy", "lexical", "hybrid"):
        by = {}
        for subset in ["all", *sorted({s["stratum"] for s in sample.values()})]:
            counts = Counter()
            recall = []
            rr = []
            kinds = Counter()
            for k, x in pred.items():
                if subset != "all" and subset != sample[k]["stratum"]:
                    continue
                label = labels[k]
                a = set(label["yes"])
                b = set(label["unknown"])
                p = x[method]
                top = p["top"]
                shown = set(p["display"])
                assert len(top) <= 3 and len(shown) <= 2 and len(top) == len(set(top))
                counts.update(
                    dict(
                        n=1,
                        yes=len(a),
                        possible=len(b),
                        shown=len(shown),
                        matches=len(a & shown),
                        uncertain=len(shown & b),
                        wrong=len(shown - a - b),
                        empty=int(not shown),
                        violations=p.get("guard_violations", 0),
                    )
                )
                kinds.update(cards[i]["trigger"] for i in shown)
                if a:
                    recall.append(len(a & set(top)) / len(a))
                    rr.append(next((1 / (i + 1) for i, v in enumerate(top) if v in a), 0))
                else:
                    counts["unconfirmed"] += 1
                    counts["abstained_unconfirmed"] += not shown
                    if not b:
                        counts["no_match"] += 1
                        counts["abstained_no_match"] += not shown
            if extra:
                counts.pop("violations", None)
            by[subset] = dict(
                raw=dict(counts),
                positive=len(rr),
                recall3=mean(recall) if rr else None,
                mrr3=mean(rr) if rr else None,
                precision2=ratio(counts["matches"], counts["shown"]),
                per_slot=counts["matches"] / (2 * counts["n"]),
                wrong_rate=ratio(counts["wrong"], counts["shown"]),
                no_match=ratio(counts["abstained_no_match"], counts["no_match"]),
                no_positive=ratio(counts["abstained_unconfirmed"], counts["unconfirmed"]),
                kinds=dict(kinds),
            )
        results[method] = by
        for k, v in by.items():
            print(
                method,
                k,
                v["recall3"],
                v["precision2"],
                v["raw"]["matches"],
                v["raw"]["wrong"],
                v["raw"]["shown"],
            )
    fixed(ART / ("followup.json" if extra else "retrieval.json"), results)


if __name__ == "__main__":
    import sys

    score("--extra" in sys.argv)
