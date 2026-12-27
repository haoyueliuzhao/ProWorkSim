"""Compare completed matched panels without changing frozen scores or retrying any jobs."""

from collections import Counter
import json
from pathlib import Path
import sys

from observe_v369 import observe, read


def key(r):
    return r["instance"], r["group"], r["seed"]


def trace(folder):
    events = read(folder / "timeline.json") or []
    c = Counter()
    receipts = set()
    for e in events:
        tag = e["event_type"]
        if tag == "assignment_result":
            h = e.get("handoff")
            if h:
                kind = "checks" if h["receipts"] else "limit" if h["latest_limit"] else "no_record"
                c["handoff_" + kind] += 1
            if e["reason"] == "reassigned":
                c["work_reassigned"] += 1
                c["no_return"] += int(e["status"] == "unreturned")
        elif tag == "organization_result":
            c["window_" + e["status"]] += 1
        elif tag == "send" and e["target"] == "A" and e["mode"] in ("explicit", "automatic_finish"):
            if e.get("provenance", {}).get("observed_checks"):
                receipts.add(e["finding"])
        elif tag == "presented" and e["actor"] == "A" and e["target"] in receipts:
            c["report_with_check_seen"] += 1
        elif tag == "artifact_checkpoint" and e["actor"] == "A" and e["status"] == "applied":
            c["applied"] += 1
        elif tag in ("check_result", "artifact_review"):
            run = e.get("result", e)
            ref = run.get("reference") or {}
            c["import_issue"] += int(bool(run.get("import_issue")))
            if (
                ref.get("tree")
                and ref["tree"] != e["project_version"]
                and run.get("invocation")
                and ref.get("invocation") == run["invocation"]
                and run.get("probe_blob") == ref.get("probe_blob")
                and all(
                    v.get("tests")
                    and not v.get("load_failure")
                    and v["status"] in ("passed", "failed")
                    for v in (ref, run)
                )
            ):
                c[ref["status"] + "_to_" + run["status"]] += 1
    return c


def compare(root, baseline="local-v368"):
    old = read(root.parent / baseline / "metrics.json")
    new = read(root / "metrics.json")
    if not old or not new:
        raise ValueError("Requires both complete score summaries")
    prior = {key(r): r for r in old["rows"]}
    status = observe(root)
    if len(prior) != 48 or set(prior) != {key(r) for r in new["rows"]} or len(new["rows"]) != 48:
        raise ValueError("Panel mismatch")
    tbl = {}
    rows = []
    for group in ("S", "F3", "D0", "D2"):
        data = [r for r in new["rows"] if r["group"] == group]
        counter = Counter()
        names = (
            "tokens",
            "owner",
            "peers",
            "osa",
            "near_cap",
            "submitted",
            "code",
            "success",
            "not_delivered_but_correct",
            "unknown",
            "requests",
            "failed_cost",
        )
        for r in data:
            bef = prior[key(r)]
            cost = r["usage"]["total"]
            s = r["success"]
            evidence = trace(root / "generation" / r["arm"] / r["instance"])
            counter.update(evidence)
            counter.update(
                dict(
                    tokens=cost,
                    owner=r["usage"]["A"],
                    osa=r["usage"].get("OSA", 0),
                    peers=sum(r["usage"].get(k, 0) for k in "BCD"),
                    near_cap=int(cost >= 4500000),
                    submitted=int(r["delivery"] is True),
                    code=int(r["code"] is True),
                    success=int(s is True),
                    not_delivered_but_correct=int(r["code"] is True and r["delivery"] is False),
                    unknown=int(s is None or r["code"] is None),
                    requests=r["usage"]["requests"],
                    failed_cost=cost if s is False else 0,
                )
            )
            for end in ("success", "code"):
                x, y = r[end], bef[end]
                change = (
                    "unknown"
                    if None in (x, y, r["code"], bef["code"])
                    else "win"
                    if x > y
                    else "loss"
                    if x < y
                    else "tie"
                )
                counter[end + "_" + change] += 1
            rows.append(
                dict(
                    instance=r["instance"],
                    arm=r["arm"],
                    code=r["code"],
                    submitted=r["delivery"],
                    success=s,
                    before_code=bef["code"],
                    before_success=bef["success"],
                    tokens=cost,
                    before_tokens=bef["usage"]["total"],
                    peak=r["peak"],
                    decisions=r["decisions"],
                    evidence=evidence,
                    outcome=r["terminal"],
                )
            )
        assert counter["tokens"] == counter["owner"] + counter["osa"] + counter["peers"]
        tbl[group] = dict(
            {name: counter[name] for name in names}, **dict(counter), before=old["groups"][group]
        )
    return dict(
        groups=tbl,
        vs_current=new["paired"],
        checks=status["totals"],
        queue=status["queue"],
        errors=status["errors"],
        checks_by_group=status["groups"],
        rows=rows,
    )


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1])), indent=2))
