"""Read-only review of the additional live arm after all decisions have been made."""

from collections import Counter
import json
from review_v35612 import IID, ART, RUN, load, checks, handoffs, measure, reassigned, review

LIVE = RUN.parent / "local-v356r12c"


def compare(rows, reference):
    ref = {r["task"]: r for r in reference}
    pairs = {r["task"]: (r, ref[r["task"]]) for r in rows if r["task"] in ref}
    by_issue = {
        iid: int(c["success"]) - int(base["success"])
        for iid, (c, base) in pairs.items()
        if None not in (c["success"], base["success"], c["code"], base["code"])
    }
    ds = list(by_issue.values())
    return dict(
        n=len(ds), wins=ds.count(1), ties=ds.count(0), losses=ds.count(-1), by_issue=by_issue
    )


def summarize(rows):
    return dict(
        completed=sum(r["code"] is not None for r in rows),
        passed=sum(r["code"] is True for r in rows),
        delivered=sum(r["success"] is True for r in rows),
        worker_tokens=sum(r["usage"].get("A", 0) + r["usage"].get("B", 0) for r in rows),
        policy_tokens=sum(r["usage"].get("OSA", 0) for r in rows),
        budget_tokens=sum(r["tokens"] for r in rows),
        operations=sum((Counter(r["accepted"]) for r in rows), Counter()),
        applied=sum(r["reassigned"] for r in rows),
    )


def unique_targets(events):
    """Sensitivity: first public receipt per exact tree and launcher/target within this trial."""
    first = {}
    for e in events:
        if e["event_type"] == "artifact_review" or (
            e["event_type"] == "check_result" and e.get("method") in {"compare", "run", "selection"}
        ):
            item = e.get("result") or e
            key = (e["project_version"], item["invocation"])
            first.setdefault(key, item["status"])
    return Counter(first.values())


def final():
    if not (LIVE / "summary.json").exists() or not (RUN / "summary.json").exists():
        raise RuntimeError("Wait until both queues close before reading comparison results")
    primary = review()
    companion = measure(LIVE, load(ART / "codex.json"))["rows"]
    arm = {k: [r for r in primary["scores"]["rows"] if r["group"] == k] for k in "SFD"}
    arm["C"] = companion
    changes = []
    decisions = []
    receipts = {}
    dedup = {key: Counter() for key in ["old", "new", "C"]}
    versions = []
    for k, rows in arm.items():
        counts = Counter()
        for row in rows:
            iid = row["task"]
            d = (LIVE if k == "C" else RUN) / "generation" / k / iid
            if not (d / "terminal.json").exists():
                continue
            if not row["accounted"] or row["tokens"] > 5_000_000:
                raise ValueError((iid, k, "cost"))
            events = load(d / "timeline.json")
            counts.update(checks(events))
            dedup["C" if k == "C" else "new"].update(unique_targets(events))
            if k != "C":
                oldroot = RUN.parent / (
                    "local-v356r11c" if (iid, k) == (IID, "S") else "local-v356r11"
                )
                dedup["old"].update(
                    unique_targets(load(oldroot / "generation" / k / iid / "timeline.json"))
                )
            term = load(d / "terminal.json")
            versions.append(
                dict(
                    task=iid,
                    group=k,
                    tree=term["tree"],
                    digest=term["digest"],
                    explicit=term["explicit_finish"],
                    status=term["delivery_status"],
                )
            )
            if k != "C":
                continue
            ops = {e["request"]: e for e in events if e["event_type"] == "partner_decision"}
            for f in (d / "calls/OSA").glob("*/decision.json"):
                a = load(f)
                e = ops.pop("codex_" + a["id"])
                if a["operation"] != e["operation"] or a["args"] != e["arguments"]:
                    raise ValueError("unmatched decision")
                decisions.append(dict(**a, event=e["event_id"], sources=e["sources"]))
            if ops:
                raise ValueError("missing live choice")
            if row["reassigned"]:
                changes.extend(
                    dict(task=iid, **v) for v in reassigned(d, handoffs(d)["assignments"])
                )
        receipts[k] = counts
    return dict(
        primary=primary,
        live=companion,
        groups={g: summarize(r) for g, r in arm.items()},
        receipts=receipts,
        first_per_version_target=dedup,
        final_versions=versions,
        vs={k: compare(companion, arm[k]) for k in "DSF"},
        live_decisions=sorted(decisions, key=lambda x: (x["task"], x["event"])),
        live_assignments=changes,
        wait=sum(a["wait_seconds"] for a in decisions),
        scope="C policy tokens use a Qwen-equivalent visible I/O proxy, not actual Codex usage. Queue times are not comparable. Same historical tasks; one sample per arm.",
    )


if __name__ == "__main__":
    print(json.dumps(final(), ensure_ascii=False, indent=2))
