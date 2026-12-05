"""Locate lost consensus positives at distinct index stages; never fit on these references."""

from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import ROOT, read, save
from collect_pattern_sites_v288 import OUT, PLAN
from proworksim import software_organization_pattern_index as idx


def run():
    root = OUT / "v288"
    res = read(root / "results.json")
    reg = read(OUT / "v287/registry.json")
    bank = read(ROOT / reg["objects"])
    by_task = {r["instance_id"]: r["index"] for r in read(PLAN)["rows"]}
    rows = []
    lost = Counter()
    types = defaultdict(Counter)
    elig = Counter()
    for row in res["rows"]:
        i = by_task[row["task"]]
        s = read(root / "states" / (str(i) + ".json"))
        pred = read(root / "predictions" / (str(i) + ".json"))
        local = {k: e for k, e in bank["episodes"].items() if e["repo"] != row["repo"]}
        pat, _ = idx.patterns(list(local.values()))
        query = idx.projection(s)
        tags = set(query["tags"])
        for fam, v in row["consensus"].items():
            for arm in row["arms"]:
                key = "yes" if v == "YES" else "no" if v == "NO" else "unresolved"
                types[fam][arm + "_" + key] += 1
                if fam in row["arms"][arm]:
                    types[fam][arm + "_" + key + "_shown"] += 1
            if v != "YES" or fam in row["arms"]["R3"]:
                continue
            shapes = {
                idx.ordered_shape(c["operations"])
                for c in s["candidates"].values()
                if idx.family(c["operations"]) == fam
            }
            if fam == "retain":
                shapes.add(())
            available = [
                p
                for p in pat.values()
                if p["stage"] == "response" and tuple(tuple(o) for o in p["shape"]) in shapes
            ]
            multi = [p for p in available if p["maturity"] == "multi_task_hypothesis"]
            context_ok = [
                p for p in multi if p["context"] in tags or p["context"] == "no_specific_signal"
            ]
            if not available:
                why = "no matching historical topology in training repositories"
            elif not multi:
                why = "topology lacks two tasks under a shared condition"
            elif fam not in tags:
                why = "project/organization projection has no corresponding specific need"
            elif not context_ok:
                why = "historical applicability condition absent from current state"
            elif pred["arms"]["R3"]["returned_before_budget"] > len(pred["arms"]["R3"]["hits"]):
                why = "possible input-cap or top-two loss"
            else:
                why = "dimension filter or rank below top two"
            lost[why] += 1
            rows.append(
                dict(
                    site=row["site"],
                    family=fam,
                    task=row["task"],
                    first_supported_explanation=why,
                    eligible_historical_contexts=len(available),
                    multi_task_contexts=len(multi),
                    current_tags=sorted(tags),
                )
            )
        for r in query["mismatches"]:
            elig[r["problem"]] += 1
    save(
        root / "miss-analysis.json",
        dict(
            by_family=types,
            projected_problem_facts=elig,
            misses=rows,
            first_failed_screen=lost,
            limitations="Attribution of an implementation screen, not a causal effect on software success. Known scope transfer through JOIN is not counted as an observed historical topology.",
        ),
    )


if __name__ == "__main__":
    run()
