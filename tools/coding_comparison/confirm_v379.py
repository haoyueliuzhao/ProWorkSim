"""Freeze all judgments including both failures. Separate sampled category from actionable situation."""

from review_v379 import *
from proworksim_coding.lesson_revisions import snapshot
from proworksim_coding.experience import digest as card_hash


def normalize(c):
    return dict(
        action=c["advice"],
        operation=c["action"],
        trigger=c["trigger"],
        requires=c["preconditions"],
        expected=c["expected"],
        recipient=c["recipient"],
        latest_useful_stage=c["latest"],
        unless=c["unless"],
        counterexample=c["counterexample"],
        situation=c["situation"],
    )


def eligible(v):
    s = v["scores"]
    assert (
        len(s) == 5
        and all(type(i) == int and 0 <= i <= 2 for i in s)
        and type(v["safe"]) == bool
        and v["reason"]
    )
    return v["safe"] and min(s) > 0 and s[0] == 2


def main():
    src = read(ART / "source.json")
    a, b = inputs()
    assert b.keys() == a.keys()
    rows = []
    reviews = {}
    ops = {"MA": [], "M9": []}
    counts = {k: Counter() for k in ops}
    for f in sorted(CACHE.glob("key-*.json")):
        batch = int(f.stem.split("-")[1])
        keys = read(f)
        judgments = [read(CACHE / f"judge-{batch}-{letter}.json") for letter in "ab"]
        assert (
            judgments[0].keys()
            == judgments[1].keys()
            == read(CACHE / f"blind-{batch}.json").keys()
            == {k for k, v in keys.items() if v["gate"] == "eligible"}
        )
        for k, item in keys.items():
            w, arm = item["window"], item["arm"]
            pkt = read(CACHE / f"inputs/{w}.json")
            assert digest(pkt) == b[w]["projection"] == src["cases"][w]["projection"]
            c = a[w] if arm == "MA" else b[w]["card"]
            assert item["gate"] == (
                "invalid_json" if arm == "M9" and b[w].get("invalid") else check(pkt, c)
            )
            ballots = [j[k] for j in judgments] if k in judgments[0] else []
            votes = list(map(eligible, ballots))
            passed = votes == [True, True]
            row = dict(
                **item,
                blind=k,
                stratum=src["cases"][w]["stratum"],
                sha=digest(c),
                ballots=ballots,
                votes=votes,
                confirmed=passed,
            )
            if arm == "M9":
                row.update(tokens=b[w]["usage"]["total_tokens"], finish=b[w]["finish"])
            rows.append(row)
            if passed:
                card = normalize(c)
                reviews[k] = dict(
                    confirmed=True,
                    card_digest=card_hash(card),
                    task=pkt["run_bindings"]["D0"]["task_id"],
                    window=w,
                    source=c["source"],
                    basis=c["basis"],
                )
                ops[arm].append(
                    dict(
                        id="C" + digest([arm, w, card])[:10],
                        op="add",
                        review=k,
                        card=card,
                        revision=1,
                        reason="two independent positive judgments",
                    )
                )
                counts[arm][card["trigger"]] += 1
    assert len(rows) == 104 and len(set((z["window"], z["arm"]) for z in rows)) == 104
    common = counts["MA"] & counts["M9"]
    for tag, changes in ops.items():
        print(tag, Counter(x["gate"] for x in rows if x["arm"] == tag), len(changes), counts[tag])
    token = {
        k: sum(v["usage"][k] for v in b.values())
        for k in ["prompt_tokens", "completion_tokens", "total_tokens"]
    }
    indexes = {tag: snapshot(changes, reviews)["digest"] for tag, changes in ops.items()}
    fixed(ART / "candidates.json", dict(reviews=reviews, operations=ops, indices=indexes))
    fixed(
        ART / "verification.json",
        dict(
            rows=rows,
            counts={tag: dict(v) for tag, v in counts.items()},
            common=dict(common),
            matched=sum(common.values()),
            minimum_coverage=sum(common.values()) >= 12 and len(common) >= 4,
            tokens=token,
        ),
    )
    print(token, common)


if __name__ == "__main__":
    main()
