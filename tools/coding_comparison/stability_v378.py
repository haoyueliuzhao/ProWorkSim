"""Compare writers under the same blind review. Preserve the original decisions unchanged."""

from inputs_v378 import PREV, ART, read, fixed
from collections import Counter


def summarize():
    prior = {
        x["window"]: x
        for x in read(PREV / "quality.json")["records"].values()
        if x["library"] == "M9"
    }
    run = read(ART / "diagnostic.json")
    by_key = {(x["window"], x["variant"]): x for x in run["review"].values()}
    gates = Counter()
    facts = Counter()
    admitted = Counter()
    changes = []
    for w, x in prior.items():
        old, new = [by_key[w, v] for v in ("P0", "R1")]
        assert x["draft_sha"] == old["sha"] and x["screen"] == old["gate"]

        def paired(c, u, v):
            c["both" if u and v else "P0" if u else "R1" if v else "neither"] += 1

        paired(gates, old["gate"] == "review", new["gate"] == "review")
        paired(facts, *[bool(t["review"] and t["review"]["scores"][0] == 2) for t in [old, new]])
        paired(admitted, old["outcome"] == "candidate", new["outcome"] == "candidate")
        if x["screen"] == "review" and (x["status"] == "active") != (old["outcome"] == "candidate"):
            changes.append(dict(window=w, original=x["review"], recheck=old["review"]))
    assert sum(admitted.values()) == 55
    out = dict(
        same_window_screen=gates,
        same_window_fact_full=facts,
        same_window_candidates=admitted,
        baseline_disagreement=changes,
    )
    fixed(ART / "sensitivity.json", out)
    print(gates, facts, admitted, [x["window"] for x in changes])


if __name__ == "__main__":
    summarize()
