"""Summarize decisions and outcomes with unfinished and unknown outcomes explicit."""

import json
import sqlite3
from run_work_view_pairs import SPEC, VERSION, ARMS, RUN


def report():
    rows = []
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        for iid in json.loads(SPEC.read_bytes())["tasks"]:
            for arm in ARMS:
                folder = RUN / "generation" / VERSION / arm / iid / "episode"
                result = (
                    json.loads((folder / "result.json").read_bytes())
                    if (folder / "result.json").exists()
                    else {}
                )
                end = (
                    json.loads((folder / "boundary.json").read_bytes())
                    if (folder / "boundary.json").exists()
                    else {}
                )
                actions = [(o.get("decision") or {}).get("action") for o in end.get("outcomes", [])]
                receipts = [
                    RUN / "scores" / VERSION / label / iid / "score.json"
                    for label in (arm, arm + "-delivery")
                ]
                scores = [
                    json.loads(p.read_bytes())["resolved"] if p.exists() else None for p in receipts
                ]
                paid = db.execute(
                    "select amount,usage from calls where method=? and task=? and status='settled'",
                    (VERSION + "/" + arm, iid),
                ).fetchall()
                usage = [json.loads(u) for _, u in paid]
                rows.append(
                    dict(
                        instance=iid,
                        arm=arm,
                        status=result.get("status", "running" if folder.exists() else "queued"),
                        termination=result.get("termination"),
                        code=scores[0],
                        delivery=scores[1],
                        score_receipts=sum(p.exists() for p in receipts),
                        requests=len(paid),
                        tokens=sum(u["total_tokens"] for u in usage),
                        input=sum(u["prompt_tokens"] for u in usage),
                        cache_hits=sum(u["prompt_cache_hit_tokens"] for u in usage),
                        nanoyuan=sum(v for v, _ in paid),
                        history_reads=actions.count("work_history_read"),
                        tests=sum(
                            actions.count(k) for k in ("run_tests", "run_patch_review_tests")
                        ),
                    )
                )
    return rows


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
