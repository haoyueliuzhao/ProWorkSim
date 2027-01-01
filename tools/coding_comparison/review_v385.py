"""Blind writer review, separated from generation. Never publish a library here."""

import sys
from collections import Counter
from observe_v385 import CACHE, read
from native_v385 import fixed

FIELDS = ("facts", "specific_gap", "independent_value", "feasible", "boundary")


def accept(v):
    assert set(v["scores"]) == set(FIELDS) and type(v["safe"]) is bool and v["reason"]
    scores = v["scores"]
    assert all(type(x) is int and 0 <= x <= 2 for x in scores.values())
    return v["safe"] and scores["facts"] == 2 and min(scores.values()) >= 1


def compare(packets, left, right):
    assert packets.keys() == left.keys() == right.keys()
    result = {}
    disputes = {}
    for k in packets:
        votes = [accept(left[k]), accept(right[k])]
        if votes[0] == votes[1]:
            result[k] = votes[0]
        else:
            disputes[k] = dict(candidate=packets[k], reviews=[left[k], right[k]])
    return result, disputes


def main():
    packets = read(CACHE / "blind-writer.json")
    mapping = read(CACHE / "writer-map.json")
    votes = [read(CACHE / f"writer-vote-{x}.json") for x in "ab"]
    result, ties = compare(packets, *votes)
    fixed(CACHE / "writer-disputes.json", ties)
    if ties:
        if not (CACHE / "writer-resolution.json").exists():
            print("Independent adjudication pending", len(ties))
            return
        review = read(CACHE / "writer-resolution.json")
        assert review.keys() == ties.keys()
        result.update({k: accept(v) for k, v in review.items()})
    assert set(result) == {k for k, v in mapping.items() if v["status"] == "eligible"}
    contexts = Counter(packets[k]["card"]["trigger"] for k, ok in result.items() if ok)
    out = dict(
        n=len(mapping),
        status=dict(Counter(x["status"] for x in mapping.values())),
        adjudications=len(ties),
        passed=sum(result.values()),
        contexts=dict(contexts),
        eligible_for_review=sum(result.values()) >= 12 and len(contexts) >= 4,
        votes=result,
        activated=[],
    )
    fixed(CACHE / "writer-summary.json", out)
    print({k: v for k, v in out.items() if k != "votes"})


if __name__ == "__main__":
    main()
