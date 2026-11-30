"""Read-only status of the OSA delivery repair comparison."""

import json
import sqlite3
from collections import Counter
from run_osa_closeout25 import ARM, PLAN, RUN, VERSION


def report():
    totals = Counter()
    details = []
    for row in json.loads(PLAN.read_bytes())["rows"]:
        iid = row["instance_id"]
        out = RUN / "generation" / VERSION / ARM / iid
        result = out / "episode/result.json"
        status = (
            json.loads(result.read_bytes())["status"]
            if result.exists()
            else "running"
            if out.exists()
            else "queued"
        )
        scores = {}
        for endpoint, label in (("code", ARM), ("delivery", ARM + "-delivery")):
            p = RUN / "scores" / VERSION / label / iid / "score.json"
            scores[endpoint] = json.loads(p.read_bytes())["resolved"] if p.exists() else None
            if isinstance(scores[endpoint], bool):
                totals[endpoint + "_known"] += 1
                totals[endpoint + "_passed"] += scores[endpoint]
        if scores["code"] is True and scores["delivery"] is False:
            totals["correct_without_delivery"] += 1
        previous = {}
        for endpoint, label in (("code", "OSA-P2.2"), ("delivery", "OSA-P2.2-delivery")):
            original = RUN / "scores/r3" / label / iid / "score.json"
            previous[endpoint] = json.loads(original.read_bytes())["resolved"]
            if isinstance(scores[endpoint], bool) and previous[endpoint] != scores[endpoint]:
                totals[endpoint + ("_gained" if scores[endpoint] else "_lost")] += 1
        totals[status] += 1
        details.append(dict(instance=iid, status=status, previous=previous, **scores))
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        costs = db.execute(
            "select status,count(*),sum(amount)/1e9,sum(tokens) from calls where method=? group by status",
            (VERSION + "/" + ARM,),
        ).fetchall()
    return dict(planned=len(details), totals=totals, ledger=costs, rows=details)


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
