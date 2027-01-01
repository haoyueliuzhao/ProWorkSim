"""Descriptive diagnostics of recommendation agreement and within-input variation."""

import json
from collections import Counter
from policy_v382 import ART, OLD, read, fixed, proposals, RULES, ARMS, contrast
from plan_v382 import CACHE


def analyze():
    actions = read(ART / "actions.json")
    prev = read(OLD / "decisions.json")["rows"]
    slots = read(OLD / "stability.json")["rows"]
    pairs = read(OLD / "pairs.json")
    audit = read(ART / "scope.json")
    controls = Counter()
    hist = {}
    results = {}
    rated = {}
    for q, meta in slots.items():
        ids = pairs[q + "A"]["advice"]
        suggestions = [RULES[x].split()[0] for x in ids]
        if not suggestions:
            for seed in "12":
                items = [actions[q + seed + a] for a in ARMS]
                controls["sets"] += 1
                controls["sets_with_mixed_scope"] += len({x["new_scope"] for x in items}) > 1
                controls["sets_with_mixed_validity"] += len({x["valid"] for x in items}) > 1
            continue
        state = json.loads(read(CACHE / "requests" / (q + "1B.json"))["messages"][1]["content"])
        for a in "BA":
            prior = prev[q + a]
            old = bool(proposals(prior["action"], state))
            cur = actions[q + "1" + a]
            assert meta["arm"][a]["full"] == cur["request"]
            hist.setdefault(a, Counter())[
                (("new" if old else "other") + "_to_" + ("new" if cur["new_scope"] else "other"))
            ] += 1
        for a in ARMS:
            for seed in "12":
                key = q + seed + a
                row = actions[key]
                uid = audit["cases"].get(key)
                yes = bool(uid) and all(audit[z][uid]["fit"] == "yes" for z in ("a", "b"))
                rated[key] = dict(row, new_scope=int(yes))
                for name in ["all", row["need"], row["stratum"], "seed" + seed]:
                    c = results.setdefault(name, {}).setdefault(a, Counter())
                    c["n"] += 1
                    c["new_scope"] += row["new_scope"]
                    c["fits"] += int(yes)
                    c["verb_match"] += int(row["operation"] in suggestions)
                    c["keep_or_focus"] += int(row["operation"] in ("KEEP", "FOCUS_OWNER"))
                    c["valid"] += row["valid"]
    fixed(ART / "robustness.json", dict(controls=controls, prior=hist, facets=results))
    # The paired outcome here is a joint positive rating, not an actual worker action.
    estimates = {}
    for label in ("all", "yes"):
        qs = sorted(
            q
            for q in slots
            if q + "1A" in rated and (label == "all" or rated[q + "1A"]["need"] == label)
        )
        estimates[label] = {
            a + "-" + b: contrast(qs, rated, a, b) for a, b in ("QB", "QA", "AB", "FA")
        }
        for a in ARMS:
            windows = Counter(sum(rated[q + s + a]["new_scope"] for s in "12") for q in qs)
            estimates[label][a] = {str(i): windows[i] for i in range(3)}
    fixed(ART / "joint-fit.json", estimates)
    print(controls, hist)
    for label, r in results.items():
        print(
            label,
            [
                (k, t["n"], t["new_scope"], t["fits"], t["verb_match"], t["keep_or_focus"])
                for k, t in r.items()
            ],
        )


if __name__ == "__main__":
    analyze()
