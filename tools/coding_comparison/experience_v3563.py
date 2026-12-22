"""Normalize historical evidence without learning weights or exposing task answers to agents."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
from measure_v351 import load

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
OUT = ART / "local-v3563"
SCHEMA = "participants-work-interaction/v1"


def encode(base, arm, iid):
    d = base / "generation" / arm / iid
    events = load(d / "timeline.json")
    grade = load(base / "scores" / arm / iid / "score.json")
    term = load(d / "terminal.json")
    observation = next(e for e in events if e["event_type"] == "opening")
    graph = observation["graph"]
    m = load(d / "arm.json")
    known = type(grade.get("resolved")) is bool and bool(term)
    if known:
        assert m["logical"] == term["tokens"]
        (export,) = [e for e in events if e["event_type"] == "export"]
        assert export["digest"] == term["digest"] and export["project_version"] == term["tree"]
    reg = load(d / "organization.json").get("registry", {})
    links = []
    for fid, r in reg.get("receipts", {}).items():
        item = reg["items"][r["artifact"]]
        event = events[r["sent"] - 1]
        assert event["actor"] == r["author"] and event["target"] == r["recipient"]
        links.append(
            dict(
                event=r["sent"],
                finding=fid,
                author=r["author"],
                recipient=r["recipient"],
                mode=event.get("mode", "unknown"),
                identity=item["digest"],
                version=item["tree"],
                shown=r["file_seen"] if item["files"] else r["seen"],
                reported=r.get("reported_use"),
                applied=r["applied"],
                integrated=r["integrated"],
                retained=bool(r["integrated"] and r["files_in_export"]),
            )
        )
    # Do not infer the objective of a legacy worker from its final solution.
    work = graph.get("work")
    if work is None:
        work = {
            p["member"]: dict(
                legacy_role=p["role"], angle=p.get("angle"), scope=p["scope"], check=p["check"]
            )
            for p in graph["team"]
        }
    fixed = arm.split("_")[0] in ("S", "S2", "K", "K2", "A0", "A1")
    opening = "fixed" if fixed else "osa" if observation["status"] == "built" else "fallback"
    choices = [
        dict(
            event=e["event_id"],
            action=e["decision"]["action"],
            order=e["decision"].get("order", []),
            focus=e["decision"].get("focus_events", []),
        )
        for e in events
        if e["event_type"] == "assessment" and e["status"] == "accepted" and e.get("decision")
    ]
    actions = [
        dict(event=e["event_id"], member=e["actor"], tools=e["tools"], tree=e["project_version"])
        for e in events
        if e["event_type"] == "action" and e.get("requests")
    ]
    checks = [
        dict(
            event=e["event_id"],
            member=e["actor"],
            tree=e["project_version"],
            status=e["status"],
            tests=e["tests"],
        )
        for e in events
        if e["event_type"] == "check_result"
        and e.get("tests")
        and e["status"] in ("passed", "failed")
    ]
    submitted = bool(term["finished"] and term["explicit_finish"]) if term else None
    return dict(
        schema=SCHEMA,
        source=str(d.relative_to(ROOT)),
        issue=iid,
        cell=arm,
        seed=m.get("seed"),
        version=base.name,
        timeline_hash=sha256((d / "timeline.json").read_bytes()).hexdigest(),
        initial=dict(
            origin=opening,
            participants=sorted(work),
            owner=graph["integrator"],
            assignments=work,
            routes={
                p["member"]: dict(
                    consumer=p["deliver_to"], needs=p["needs"], contacts=p["contacts"]
                )
                for p in graph["team"]
            },
        ),
        osa_choices=choices,
        actions=actions,
        transfers=links,
        checks=checks,
        outcome=dict(
            code=grade.get("resolved") if known else None,
            submitted=submitted,
            success=grade["resolved"] and submitted if known else None,
            tree=term.get("tree"),
            tokens=term.get("tokens", load(d / "interruption.json").get("tokens")),
            stop=term.get("termination", "interrupted"),
        ),
        # This marks availability for review, never automatic eligibility to condition the next run.
        review_candidate=known and opening == "osa",
        contribution=None,
        novelty=None,
    )


def sources():
    for line in (ART / "local-v357-history/records.jsonl").read_text().splitlines():
        x = json.loads(line)
        parts = Path(x["origin"]["directory"]).parts
        yield ROOT / parts[0] / parts[1], parts[-2], x["issue"]
    for x in load(ROOT / "runs/local-v356r1/metrics.json")["rows"]:
        if x["group"] == "M0":
            yield ROOT / ("runs/local-" + x["revision"]), x["arm"], x["task"]


def main():
    root = ROOT / "runs/local-v356r2"
    rows = [encode(*key) for key in sources()]
    if (root / "metrics.json").is_file():
        for x in load(root / "metrics.json")["rows"]:
            if x["complete"]:
                rows.append(encode(root, x["arm"], x["task"]))
    assert len(rows) == len(set(r["source"] for r in rows))
    held = {x["task"] for x in load(ART / "local-v356/reserve.json")["rows"]}
    assert not (held & {r["issue"] for r in rows})
    OUT.mkdir(exist_ok=True)
    # Local details; versioned public index contains no worker messages or grading material.
    f = ROOT / "runs/experience-v3563.jsonl"
    tmp = f.with_suffix(".tmp")
    with tmp.open("w") as stream:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=stream)
    tmp.replace(f)
    stats = dict(
        schema=SCHEMA,
        rows=len(rows),
        issues=len(set(r["issue"] for r in rows)),
        per_version=Counter(r["version"] for r in rows),
        origins=Counter(r["initial"]["origin"] for r in rows),
        unknown=sum(r["outcome"]["code"] is None for r in rows),
        candidates=sum(r["review_candidate"] for r in rows),
        heldout_intersection=0,
        online_use=False,
        content_sha256=sha256(f.read_bytes()).hexdigest(),
    )
    (OUT / "history.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
