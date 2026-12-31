"""G2 readout. Partial pairs are reported separately from complete two-seed effects."""

import json
from collections import Counter
from native_v377 import ART, RAW, r, read
from intake_v376 import sha
from evidence_v376 import record


def collect(plan, root, *, detail=False):
    stats = {g: Counter() for g in plan["arms"]}
    cells = {}
    traces = []
    for iid, arm in plan["jobs"]:
        group, seed = arm.split("-")
        a = stats[group]
        a["registered"] += 1
        d = root / "generation" / arm / iid
        s = root / "scores" / arm / iid / "score.json"
        if not d.exists():
            continue
        a["started"] += 1
        if not (d / "terminal.json").exists():
            a["interrupted"] += (d / "interruption.json").exists()
            continue
        t = read(d / "terminal.json")
        a["generated"] += 1
        a["terminal_tokens"] += t["tokens"]
        a["submitted"] += t["finished"]
        assert t["tokens"] <= plan["cap"]
        if not s.exists():
            continue
        score = read(s)
        assert score["patch_sha256"] == sha(read(d / "prediction.json")["model_patch"].encode())
        assert type(score["resolved"]) is bool
        a["scored"] += 1
        a["review_empty"] += score.get("parsed") == 0
        a["code"] += score["resolved"]
        passed = t["finished"] and score["resolved"]
        a["correct_delivery"] += passed
        cells[iid, group, int(seed)] = int(passed)
        if detail:
            trace = record(d)
            displayed = {c for w in trace["decisions"] for c in w["displayed"]}
            library = plan["libraries"].get(group)
            valid = {x["id"] for x in read(ART / "libraries.json")[library]} if library else set()
            if not displayed <= valid:
                raise ValueError("cross-condition leakage")
            traces.append(dict(iid=iid, arm=arm, **trace))
    contrasts = {}
    for left, right in [("D+A", "D0"), ("D0", "S"), ("D+A", "S")]:
        counts = Counter()
        means = {}
        for iid in plan["pro"]:
            diffs = []
            for seed in plan["seeds"]:
                x = cells.get((iid, left, seed))
                y = cells.get((iid, right, seed))
                if x is None or y is None:
                    continue
                counts["both" if x and y else left if x else right if y else "neither"] += 1
                diffs.append(x - y)
            if len(diffs) == len(plan["seeds"]):
                means[iid] = sum(diffs) / len(diffs)
        contrasts[left + " minus " + right] = dict(
            seed_pairs=counts,
            complete_tasks=len(means),
            effect=sum(means.values()) / len(means) if means else None,
        )
    return dict(arms=stats, contrasts=contrasts, traces=traces)


if __name__ == "__main__":
    import sys

    print(
        json.dumps(
            collect(
                read(ART / "G2.json"), r.DATA / "runs/local-v377g2", detail="--traces" in sys.argv
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
