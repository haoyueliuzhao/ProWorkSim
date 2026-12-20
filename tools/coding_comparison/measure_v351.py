"""Event time, receipt and paired outcomes. No hidden material or model reasoning."""

from pathlib import Path
from collections import Counter
import json
import sys


def load(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def measure(root, plan):
    rows = []
    progress = [
        json.loads(s) for s in (root / "progress.jsonl").read_text().splitlines() if s.endswith("}")
    ]
    ended = {(x["task"], x["arm"]) for x in progress if x["event"] == "generate_end"}
    for task, arm in plan["jobs"]:
        f = root / "generation" / arm / task
        term = load(f / "terminal.json")
        meta = load(f / "arm.json")
        org = load(f / "organization.json")
        code = load(root / "scores" / arm / task / "score.json").get("resolved")
        events = load(f / "timeline.json") or []
        offset = max([x["event_id"] for x in events if x["event_type"] == "resume"] or [0])
        seq = events[offset:]

        def of(k):
            return [x for x in seq if x["event_type"] == k]

        def new(i):
            return bool(i and i > offset)

        calls = Counter(x["status"] for x in of("assessment"))
        active = {
            x["source_event"]: x["event_id"] for x in of("transition") if x["status"] == "ACTIVE"
        }
        proposals = [
            dict(
                id=p["event_id"],
                dims=p["structural"],
                active=active.get(p["event_id"]),
                order=p["order"],
            )
            for p in of("proposal")
        ]
        reg = org.get("registry", {})
        links = []
        for fid, item in reg.get("receipts", {}).items():
            product = reg["items"][item["artifact"]]
            if not any(
                new(item[k])
                for k in ("sent", "seen", "file_seen", "applied", "integrated", "reported_use")
            ):
                continue
            links.append(
                dict(id=fid, created=product["created"], patch=bool(product["files"]), **item)
            )
        # Use temporal edges as observations only. File matches are not adoption.
        edges = [
            dict(
                event=e["event_id"],
                time=e["event_time"],
                actor=e["actor"],
                target=e["target"],
                kind=e["event_type"],
                status=e["status"],
                tree=e["project_version"],
                tokens=e.get("tokens"),
                path=e.get("path"),
                paths=e.get("paths"),
                finding=e.get("finding"),
                source=e["source_event"],
            )
            for e in seq
            if e["event_type"]
            in {
                "send",
                "presented",
                "file_view_attempt",
                "artifact_checkpoint",
                "reported_reply",
                "action",
                "transition",
                "review",
                "mismatch",
                "mismatch_end",
            }
        ]
        if org and not (f / "observed_edges.json").exists():
            (f / "observed_edges.json").write_text(json.dumps(edges))
        start = meta.get("opening", {})
        rows.append(
            dict(
                task=task,
                arm=arm,
                seed=meta.get("seed"),
                code=code,
                delivered=bool(term.get("finished") and code) if type(code) is bool else None,
                stage="scored"
                if type(code) is bool
                else "unresolved"
                if (task, arm) in ended
                else "pending",
                termination=term.get("termination"),
                logical=meta.get("logical"),
                branch=meta.get("physical_worker_branch"),
                opening=start,
                seconds=meta.get("seconds_after_fork", 0) + start.get("seconds", 0),
                fallback=any(x["event_type"] == "opening_fallback" for x in events),
                calls_after_fork=calls,
                review_count=len(of("review")),
                proposals=proposals,
                routed_focus=sum(bool(x["focus"]) for x in of("context_presented")),
                links=links,
                initial_exposure=[
                    dict(member=x["actor"], event=x["event_id"], status=x["status"])
                    for x in of("context_presented")
                    if x["status"] == "independent"
                ],
                remaining_mismatch=org.get("open_gaps"),
                resizes=len(list(f.glob("calls/*/*/resize.json"))),
            )
        )
    totals = {}
    for a in plan["arms"]:
        g = [r for r in rows if r["arm"] == a]
        scored = [r for r in g if r["code"] is not None]
        success = sum(r["delivered"] for r in scored)
        cost = sum(r["logical"] or 0 for r in g)
        totals[a] = dict(
            n=len(g),
            known=len(scored),
            resolved=sum(r["code"] for r in scored),
            correct=success,
            logical=cost,
            per_correct=cost / success if success else None,
        )
    starts = list((root / "opening").glob("*/*/sealed.json"))
    observed = sum(r["branch"] or 0 for r in rows) + sum(load(p)["tokens"] for p in starts)
    return dict(
        groups=totals, physical_with_returned_account=observed, openings=len(starts), rows=rows
    )


if __name__ == "__main__":
    root = Path("runs") / sys.argv[1]
    print(
        json.dumps(
            measure(root, load(Path("artifacts") / root.name / "protocol.json"))["groups"], indent=2
        )
    )
