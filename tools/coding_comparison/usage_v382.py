"""Per-call reproduction keys; counted exactly once regardless of validity."""

from writer_v382 import ART, read, fixed, ROOT
from collections import Counter, defaultdict
import csv, json


def collect():
    plan = read(ART / "plan.json")["calls"]
    writer = read(ART / "writer.json")["records"]
    rows = read(ART / "actions.json")
    writers = {v["window"] + v["arm"]: v for v in writer.values()}
    assert set(plan) == rows.keys() | writers.keys()
    slots = {
        x["task"]: x["slot"]
        for x in map(json.loads, (ROOT.parent / "progress.jsonl").read_text().splitlines())
        if x["event"] == "generate"
    }
    totals = defaultdict(Counter)
    records = []
    for k, c in plan.items():
        if c["kind"] == "writer":
            item = writers[k]
            group = k[0] + c["arm"]
            usage = item["usage"]
            gate = item["gate"]
            passed = item["accepted"]
        else:
            item = rows[k]
            group = c["arm"]
            usage = item
            gate = item["status"]
            passed = ""
        cost = {x: usage[x] for x in ("input", "output", "cached", "thinking", "total")}
        totals[group].update(cost)
        totals[group]["n"] += 1
        records.append(
            dict(
                key=k,
                stage=c["kind"],
                case=c["case"],
                arm=c["arm"],
                seed=c["seed"],
                slot=slots[k],
                gate=gate,
                lesson_pass=passed,
                operation=item.get("operation"),
                new_scope=item.get("new_scope"),
                **cost,
                request=usage["request"],
            )
        )
    fixed(ART / "cost.json", {k: dict(v) for k, v in totals.items()})
    with (ART / "calls.csv").open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(records)
    print(len(records), {k: v["total"] for k, v in totals.items()})


if __name__ == "__main__":
    collect()
