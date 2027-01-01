"""Link decision attempts to real requests, assignments, receipts and independent outcome fields."""

from inputs_v379 import ART, CACHE, PREV, read, fixed, digest
from analysis_v378 import ROOT, load
from collections import Counter, defaultdict
import re


def classify(score, log, term):
    if score.get("resolved") is True:
        outcome = "pass"
    elif re.search(
        r"cannot allocate memory|no such host|resource temporarily unavailable|killed by signal|dial tcp",
        log,
        re.I,
    ):
        outcome = "runner_signal"
    elif re.search(r"\[build failed\]|\.go:\d+:\d+: |compilation failed", log, re.I):
        outcome = "compilation"
    elif re.search(r"E\s+(?:Name|Import|Type|Attribute|ModuleNotFound)Error:|ReferenceError:", log):
        outcome = "load_or_runtime"
    elif re.search(r"--- FAIL: Test|AssertionError|^FAILED ", log, re.M) or score.get("parsed", 0):
        outcome = "test_failure" if score.get("resolved") is False else "unknown"
    else:
        outcome = "unknown"
    return dict(
        result=outcome,
        submitted=term["finished"],
        delivery=(
            "submitted"
            if term["finished"]
            else "sdk_no_submit"
            if term["termination"] == "finished"
            else term["termination"]
        ),
        official=score.get("resolved"),
        parsed=score.get("parsed"),
    )


def link(t, ev):
    report = {}
    by_event = defaultdict(dict)
    for e in ev:
        if e["actor"] == "A" and e["event_type"] in {
            "sdk_delivery",
            "presented",
            "attachment_presented",
        }:
            by_event[e["source_event"]][e["event_type"]] = e["event_id"]
    for f in t["findings"]:
        if f["kind"] != "send":
            continue
        eid = f["event"]
        msg = ev[eid - 1]
        if msg["target"] != "A":
            continue
        report[eid] = dict(
            assignment=f["assignment"],
            ref=f["ref"],
            artifact=msg.get("artifact"),
            sdk=by_event[eid].get("sdk_delivery"),
            request=f["presented"],
            attachment=by_event[eid].get("attachment_presented"),
            applied=f["applied"],
            verified_after_application=[
                x["event_id"]
                for i in f["applied"]
                for x in ev[i:]
                if x["actor"] == "A"
                and x["event_type"] == "check_result"
                and x["project_version"] == ev[i - 1]["project_version"]
                and x.get("tests")
                and x["status"] in ("passed", "failed")
            ],
            novel=None,
            content_used=None,
            resolved_by_report=None,
        )
    links = []
    for d in t["decisions"]:
        row = {
            k: d.get(k)
            for k in [
                "retrieval",
                "eligible",
                "displayed",
                "decision",
                "action",
                "cited",
                "binding",
                "status",
                "worker_actions",
                "tests",
                "artifacts",
                "evidence",
            ]
        }
        row.update(
            request=d.get("request"),
            considered=None,
            changed_because_of_card=None,
            reports=[x for x in d.get("evidence", []) if x in report],
        )
        if d["decision"]:
            result = next(
                (
                    x
                    for x in ev[d["decision"] :]
                    if x["event_type"] == "organization_result"
                    and x["source_event"] == d["decision"]
                ),
                None,
            )
            row["activation"] = (
                result["event_id"] if result and result["status"] == "activated" else None
            )
        links.append(row)
    return dict(
        arm=t["arm"],
        iid=t["iid"],
        decisions=links,
        reports=report,
        official=t["official"],
        submitted=t["submitted"],
    )


def main():
    plan = read(PREV / "G2.json")
    labels = {iid: f"C{j:02d}" for j, iid in enumerate(plan["pro"], 1)}
    counts = defaultdict(Counter)
    traces = []
    failures = []
    citations = []
    for t in load()["traces"]:
        iid = t["iid"]
        arm = t["arm"]
        g = arm.split("-")[0]
        stats = counts[g]
        folder = ROOT / "generation" / arm / iid
        s = ROOT / "scores" / arm / iid
        ev = read(folder / "timeline.json")
        term = read(folder / "terminal.json")
        score = read(s / "score.json")
        assert term["finished"] == t["submitted"] and score["resolved"] == t["official"]
        log = (
            "\n".join(p.read_text(errors="replace") for p in sorted(s.glob("*.tail")))
            if score["parsed"] == 0
            else ""
        )
        result = classify(score, log, term)
        if score["parsed"] == 0 or not term["finished"]:
            failures.append(
                dict(task=labels[iid], arm=arm, log_hash=digest(log) if log else None, **result)
            )
        l = link(t, ev)
        traces.append(l)
        for e in ev:
            if e["event_type"] == "partner_decision" and e["status"] == "invalid":
                z = e["error"]
                kind = (
                    "zero"
                    if z.startswith("Received 0")
                    else "multi"
                    if z.startswith("Received ")
                    else "duplicate"
                    if z.startswith("Already assigned")
                    else "route"
                    if "validation error for ROUTE" in z
                    else "other"
                )
                stats["invalid_" + kind] += 1
        for p in l["reports"].values():
            stats["direct_returns"] += 1
            for k in ["sdk", "request", "attachment", "applied", "verified_after_application"]:
                stats[k] += bool(p[k])
        for d in l["decisions"]:
            if d["cited"]:
                citations.append(
                    dict(
                        task=labels[iid],
                        arm=arm,
                        **{
                            k: d[k]
                            for k in (
                                "retrieval",
                                "decision",
                                "action",
                                "status",
                                "cited",
                                "reports",
                            )
                        },
                    )
                )
    save(traces)
    print(dict(counts))
    print(
        Counter(x["result"] for x in failures if x["parsed"] == 0),
        Counter(x["delivery"] for x in failures if not x["submitted"]),
    )
    fixed(
        ART / "handoffs.json",
        dict(
            digest=digest(traces),
            counts={k: dict(v) for k, v in counts.items()},
            cases=failures,
            citations=citations,
        ),
    )


def save(traces):
    for t in traces:
        t["reports"] = {str(k): v for k, v in t["reports"].items()}
    fixed(CACHE / "lineage.json", traces)


if __name__ == "__main__":
    main()
