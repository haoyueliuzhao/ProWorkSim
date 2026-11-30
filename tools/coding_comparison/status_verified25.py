"""Read the planned denominator. A failed positive control leaves the model outcome unknown."""

from collections import Counter
import json
from pathlib import Path
import sqlite3
from verified25_provider import ROOT, RUN


def status():
    plan = json.loads((ROOT / "artifacts/coding-baselines-25-20261130/panel.json").read_text())
    counts = {}
    rows = []
    for method in plan["methods"]:
        group = Counter()
        for r in plan["rows"]:
            iid = r["instance_id"]
            episode = RUN / "generation/r1" / method / iid

            def score(name):
                f = RUN / "scores/r1" / name / iid / "score.json"
                return json.loads(f.read_text())["resolved"] if f.is_file() else None

            control = score("gold")
            result = score(method)
            if not (episode / "status.json").exists():
                state = "running" if episode.exists() else "queued"
            elif not (episode / "prediction.json").exists():
                state = "generation_unknown"
            elif not (RUN / "scores/r1" / method / iid / "score.json").exists():
                state = "awaiting_score"
            elif not (RUN / "scores/r1/gold" / iid / "score.json").exists():
                state = "awaiting_control"
            elif control is not True or result is None:
                state = "grading_unknown"
            else:
                state = "resolved" if result else "unresolved"
            group[state] += 1
            rows.append(dict(method=method, instance=iid, state=state, raw=result, gold=control))
        counts[method] = dict(group)
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        ledger = [
            dict(method=m, status=s, calls=n, tokens=t, nanoyuan=c)
            for m, s, n, t, c in db.execute(
                "select method,status,count(*),sum(tokens),sum(amount) from calls group by 1,2"
            )
        ]
    return dict(counts=counts, rows=rows, ledger=ledger)


if __name__ == "__main__":
    d = status()
    print(json.dumps(dict(counts=d["counts"], ledger=d["ledger"]), indent=2))
