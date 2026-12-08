"""Seal the six-task development result after every planned condition has an official endpoint."""

import json
from report_autonomous_v305 import ROOT, V, report


def close():
    result = report()
    rows = result["rows"]
    if len({(r["task"], r["arm"]) for r in rows}) != 18 or any(
        type(r["code"]) is not bool or type(r["delivery"]) is not bool or r["status"] != "closed"
        for r in rows
    ):
        raise ValueError("Panel has ungraded or interrupted slots")
    if (
        result["cumulative_pending"]
        or sum(r["nanoyuan"] for r in rows) != result["cumulative_settled"]
    ):
        raise ValueError("Cannot reconcile all settled calls with the shared batch ledger")
    summary = {}
    for bench in ("Verified", "FeatureBench"):
        summary[bench] = {}
        for arm in ("S", "K", "F0"):
            group = [r for r in rows if r["benchmark"] == bench and r["arm"] == arm]
            summary[bench][arm] = dict(
                tasks=len(group),
                code=sum(r["code"] for r in group),
                delivery=sum(r["delivery"] for r in group),
                new_tokens=sum(r["new_tokens"] for r in group),
                nanoyuan=sum(r["nanoyuan"] for r in group),
            )
    result["benchmark_totals"] = summary
    dest = ROOT / "artifacts" / V / "completed-panel.json"
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    close()
