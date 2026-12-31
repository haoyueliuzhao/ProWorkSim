"""One source and event validation policy. Blind review must precede library assembly."""

from source_v377 import ART, LOCAL, read, fixed, digest, r
from collections import Counter
import re, json, sys

FIELDS = "category public_trigger supporting_events alternative_explanation organizational_action expected_evidence recipient latest_useful_stage unless counterexample".split()


def screen(v, c):
    if c is None:
        return "abstained"
    if not isinstance(c, dict) or set(c) != set(FIELDS):
        return "shape"
    if not all(isinstance(c[k], str) and c[k].strip() for k in FIELDS if k != "supporting_events"):
        return "type"
    if c["category"] != v["category"] or c["public_trigger"] not in v["triggers"]:
        return "scope"
    refs = c["supporting_events"]
    if not isinstance(refs, list) or not refs or not all(isinstance(x, str) for x in refs):
        return "references"
    domain = {
        f"{a}:{e[0]}"
        for a, events in [("S", v["S"]), ("D0", v["prior"] + v["now"] + v["next"])]
        for e in events
    }
    normalized = {e.removeprefix("arm:") for e in refs}
    if not normalized <= domain:
        return "unknown_event"
    if not normalized.intersection("D0:" + str(e[0]) for e in v["now"]):
        return "no_current_event"
    if any(
        len(c[k].split()) > n
        for k, n in [
            ("organizational_action", 28),
            ("expected_evidence", 18),
            ("unless", 18),
            ("latest_useful_stage", 18),
        ]
    ):
        return "length"
    return "review"


def blind():
    cfg = read(ART / "source.json")
    primary = {k: c for f in sorted(LOCAL.glob("astra-*.json")) for k, c in read(f).items()}
    assert set(primary) == set(cfg["cases"])
    groups = [{} for _ in range(3)]
    table = {}
    stats = Counter()
    for j, (w, z) in enumerate(cfg["cases"].items()):
        v = read(LOCAL / (w + ".json"))
        m = read(r.DATA / "runs/local-v377m/generation/M9" / w / "summary.json")
        assert m["projection"] == digest(v) == z["projection"] and m["finish"] == "stop"
        pair = {}
        for label, c in [("MA", primary[w]), ("M9", m["card"])]:
            key = "C" + digest([label, z["sha"], c])[:9]
            result = screen(v, c)
            stats[label, result] += 1
            table[key] = dict(window=w, library=label, status=result, draft=c)
            if result == "review":
                pair[key] = dict(
                    c, supporting_events=[e.removeprefix("arm:") for e in c["supporting_events"]]
                )
        if pair:
            groups[j % 3][w] = dict(input=v, drafts=dict(sorted(pair.items())))
    fixed(LOCAL / "drafts.json", table)
    for j, g in enumerate(groups):
        fixed(LOCAL / f"blind-{j}.json", g)
        print(j, len(g), sum(len(x["drafts"]) for x in g.values()))
    print(stats)


if __name__ == "__main__":
    blind()
