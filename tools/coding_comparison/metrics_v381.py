"""Display-based recall and explicit, separately reported negative controls."""

from collections import Counter
from statistics import mean
from recall_v381 import ART, OLD, LAST, PREV, CACHE, read, fixed, bind, RULES, reference, replay
from eval_v380 import agreement


def summarize(pred, labels, mode):
    c = Counter()
    rec = []
    rerec = []
    for key, methods in pred.items():
        t = methods[mode]
        yes = set(labels[key]["yes"])
        unknown = set(labels[key]["unknown"])
        shown = set(t["display"])
        assert len(shown) == len(t["display"]) <= 2
        c.update(
            dict(
                n=1,
                display=len(shown),
                hit=len(shown & yes),
                wrong=len(shown - yes - unknown),
                unknown=len(shown & unknown),
                repeats=len(t["repeated"]),
                silent=int(not shown),
                positive=int(bool(yes)),
                useful=int(bool(yes & shown)),
            )
        )
        if yes:
            rec.append(len(yes & shown) / len(yes))
        elif not unknown:
            c["strict_negative"] += 1
            c["correct_silence"] += not shown
        prior = yes & set(t["changed_prior"])
        if prior:
            c["changed_eligible"] += len(prior)
            c["refound"] += len(prior & shown)
            rerec.append(len(prior & shown) / len(prior))

    def ratio(a, b):
        return c[a] / c[b] if c[b] else None

    return dict(
        counts=dict(c),
        recall2=mean(rec) if rec else None,
        precision2=ratio("hit", "display"),
        error_rate=ratio("wrong", "display"),
        no_match=ratio("correct_silence", "strict_negative"),
        repeat=ratio("repeats", "display"),
        rediscovery=ratio("refound", "changed_eligible"),
        macro_rediscovery=mean(rerec) if rerec else None,
    )


def negatives(base):
    # Counterfactual controls only. After all peers have left, no candidate,
    # report or blocker is available; the task has only one remaining decision.
    rows = []
    for j, trigger in enumerate(
        (
            "candidate",
            "completion",
            "closing",
            "no_new_product",
            "report",
            "patch",
            "start",
            "review_gap",
        )
    ):
        s = dict(
            task=dict(
                issue="A alone can finish the remaining administrative step.", requirements={}
            ),
            organization=dict(active={"A": {}}, pending=[]),
            triggers=[trigger],
            tools=["KEEP"],
            routable=[],
            owner_known=[],
            evidence=dict(signals=[]),
            recent={"A": dict(status="starting", steps=0, edits=0)},
            artifact=dict(tree="base", candidate=None),
            facts=["solo", "no_candidate", "closing"],
        )
        rows.append(dict(iid="control" + str(j), arm="control", window=1, state=s, q=f"C{j}"))
    # All KEEP cards in this library require a candidate, evidence or a peer.
    assert not any(c["operation"] == "KEEP" and set(c["requires"]) <= set(s["facts"]) for c in base)
    return rows


def main():
    old = read(OLD / "relevance.json") | read(OLD / "extra-relevance.json")
    for suffix in ["", "-next"]:
        old.update(read(LAST / f"labels{suffix}.json")["consensus"])
    a, b = [read(CACHE / f"labels-{v}.json") for v in "ab"]
    p = read(ART / "retrieval.json")
    assert p["heldout"].keys() == a.keys() == b.keys()
    assert len(old) == 180 and old.keys() == p["development"].keys()
    joint = {q: agreement(a[q], b[q]) for q in a}
    fixed(ART / "labels.json", dict(a=a, b=b, consensus=joint))
    cards = bind(read(PREV / "libraries.json")["MA"], RULES)
    _, refs = reference()
    neg = replay(negatives(cards), cards, refs)
    table = {}
    for n, pred, tags in [
        ("old120", {k: v for k, v in p["development"].items() if k[0] in "QH"}, old),
        ("xy60", {k: v for k, v in p["development"].items() if k[0] in "XY"}, old),
        ("new30", p["heldout"], joint),
        ("synthetic8", neg, {k: dict(yes=[], unknown=[]) for k in neg}),
    ]:
        table[n] = {mode: summarize(pred, tags, mode) for mode in ("legacy", "bm25", "hybrid")}
        for m, v in table[n].items():
            print(n, m, v["counts"])
    fixed(ART / "metrics.json", dict(groups=table, controls=neg))


if __name__ == "__main__":
    main()
