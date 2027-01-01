"""Compare independent judgments with a frozen, chronological replay."""

from collections import Counter
from statistics import mean
from inputs_v380 import ART, CACHE, read, fixed, digest


def agreement(a, b):
    universe = set(range(51))
    for x in (a, b):
        ids = x["yes"] + x["unknown"]
        if not set(ids) <= universe or len(ids) != len(set(ids)) or not x["reason"]:
            raise ValueError("invalid labels")
    yes = set(a["yes"]) & set(b["yes"])
    no = universe - set(a["yes"] + b["yes"] + a["unknown"] + b["unknown"])
    return dict(yes=sorted(yes), unknown=sorted(universe - yes - no))


def score(rows, labels, m):
    counts = Counter()
    recall = []
    rr = []
    use = Counter()
    for key, x in rows.items():
        r = x["predictions"][m]
        top = r["top"]
        shown = set(r["display"])
        assert (
            len(top) <= 3
            and len(top) == len(set(top))
            and len(shown) <= 2
            and len(shown) == len(r["display"])
        )
        # v379 hybrid diversifies by trigger over the full ranking. Its second
        # display may be below rank three. Keep the two endpoints distinct.
        assert (shown | set(top)) <= set(range(51))
        assert m == "hybrid" or shown <= set(top)
        yes = set(labels[key]["yes"])
        unsure = set(labels[key]["unknown"])
        counts.update(
            dict(
                windows=1,
                shown=len(shown),
                matches=len(yes & shown),
                uncertain=len(shown & unsure),
                wrong=len(shown - yes - unsure),
                empty=int(not shown),
                reference=len(yes),
                useful_windows=int(bool(yes & shown)),
            )
        )
        use.update(shown)
        if yes:
            recall.append(len(yes & set(top)) / len(yes))
            rr.append(next((1 / (j + 1) for j, i in enumerate(top) if i in yes), 0))
        elif not unsure:
            counts["no_match"] += 1
            counts["correct_silence"] += not shown
    return dict(
        **counts,
        positive=len(recall),
        recall3=mean(recall) if recall else None,
        mrr3=mean(rr) if rr else None,
        precision2=counts["matches"] / counts["shown"] if counts["shown"] else None,
        no_match_accuracy=counts["correct_silence"] / counts["no_match"]
        if counts["no_match"]
        else None,
        unique=len(use),
    )


def main(second=False):
    suffix = "-next" if second else ""
    pred = read(ART / f"predictions{suffix}.json")
    panel = read(CACHE / f"windows{suffix}.json")
    a, b = [read(CACHE / f"labels{suffix}-{v}.json") for v in "ab"]
    assert a.keys() == b.keys() == pred.keys() == panel.keys() and len(pred) == 30
    assert all(digest(panel[k]) == pred[k]["sha"] for k in pred)
    joint = {k: agreement(a[k], b[k]) for k in a}
    refs = dict(a=a, b=b, consensus=joint)
    out = {}
    modes = ["legacy", "hybrid", "frequency", "cases"]
    if second:
        modes += ["unrestricted", "state_change"]
    for tag, y in refs.items():
        out[tag] = {m: score(pred, y, m) for m in modes}
    shared = sum(len(v["yes"]) for v in joint.values())
    union = sum(len(set(a[k]["yes"]) | set(b[k]["yes"])) for k in a)
    by_repo = {
        repo: {
            m: score({q: x for q, x in pred.items() if x["repo"] == repo}, joint, m) for m in modes
        }
        for repo in sorted(set(x["repo"] for x in pred.values()))
    }
    fixed(ART / f"labels{suffix}.json", refs)
    fixed(
        ART / f"metrics{suffix}.json",
        dict(results=out, intersection=shared, union=union, by_repo=by_repo),
    )
    print(shared, union)
    for m, x in out["consensus"].items():
        print(m, x)


if __name__ == "__main__":
    import sys

    main("--next" in sys.argv)
