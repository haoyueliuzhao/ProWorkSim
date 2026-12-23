"""Read the frozen run without changing it. Preserve missing scores and unproven adoption."""

from collections import Counter
import json
from pathlib import Path

from audit_v35610 import describe
from measure_v351 import load
from measure_v3569 import measure

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v35611"
RUN = ROOT.parent / "ProWorkSim/runs/local-v356r11"


def handoffs(d):
    events = load(d / "timeline.json") or []
    reg = load(d / "organization.json").get("registry", {})
    observations = describe(d)
    seen = set()
    outputs = {}
    for e in events:
        eid = e["event_id"]
        if e["event_type"] == "send" and e["actor"] == "B" and e["target"] == "A":
            fid = e["finding"]
            r = reg.get("receipts", {}).get(fid, {})
            digest = reg.get("items", {}).get(e.get("artifact"), {}).get("digest")
            signature = ("patch" if e.get("has_patch") else "report", digest)
            outputs[eid] = dict(
                finding=fid,
                mode=e.get("mode"),
                tree=e["project_version"],
                kind=signature[0],
                new_digest=signature not in seen if digest else None,
                presented=r.get("seen"),
                owner_claim=r.get("reported_use"),
                applied=r.get("applied"),
                integrated=r.get("integrated"),
                files_in_export=r.get("files_in_export"),
                evidence_value="review_required",
            )
            if digest:
                seen.add(signature)
        if e["event_type"] in ("artifact_review", "check_result"):
            r = e.get("result") or e
            if r["status"] not in ("passed", "failed") or not r.get("tests"):
                continue
            tree = r.get("tree") or e["project_version"]
            target = r.get("test_target") or r.get("target")
            sig = ("test", tree, target, r["status"], r["tests"])
            if e["event_type"] == "artifact_review" and e["actor"] == "B":
                notice = next(
                    (
                        a
                        for a in events
                        if a["event_type"] == "review_presented"
                        and a["actor"] == "A"
                        and a["source_event"] == eid
                    ),
                    None,
                )
                outputs[eid] = dict(
                    kind="test",
                    tree=tree,
                    target=target,
                    status=r["status"],
                    tests=r["tests"],
                    new_result_tuple=sig not in seen if target else None,
                    presented=notice["event_id"] if notice else None,
                    at_owner_version=notice["status"] if notice else None,
                    evidence_value="review_required",
                )
            seen.add(sig)
    for row in observations["assignments"]:
        source = events[row["source"] - 1]
        row["question"] = source["assignment"]
        row["outputs"] = [
            dict(event=i, **result)
            for i, result in outputs.items()
            if i > row["source"] and events[i - 1]["organization_version"] == row["version"]
        ]
    observations.update(
        public_arguments=Counter(
            e["status"] for e in events if e["event_type"] == "public_test_arguments"
        ),
        capped=sum(
            int(e.get("requested_seconds", 0)) > e["seconds"]
            for e in events
            if e["event_type"] == "public_test_arguments" and e["status"] == "valid"
        ),
        empty_reminders=[
            e["event_id"] for e in events if e["event_type"] == "empty_finish_reminder"
        ],
    )
    return observations


def report():
    plan = load(ART / "protocol.json")
    scores = measure(RUN, plan)
    for match in scores["paired"].values():
        delta = list(match["by_issue"].values())
        match.update(wins=delta.count(1), ties=delta.count(0), losses=delta.count(-1))
    previous = {t for t, _ in load(ART.parent / "local-v35610/protocol.json")["jobs"]}
    scores["by_panel"] = {}
    for label, keep in [("previous_six", True), ("additional_two", False)]:
        part = [r for r in scores["rows"] if (r["task"] in previous) == keep]
        scores["by_panel"][label] = {}
        for g in "SFD":
            rows = [r for r in part if r["group"] == g]
            scores["by_panel"][label][g] = dict(
                tasks=len(rows),
                scored=sum(r["code"] is not None for r in rows),
                delivered=sum(r["success"] is True for r in rows),
                code=sum(r["code"] is True for r in rows),
                tokens=sum(r["tokens"] for r in rows),
            )
    observations = {}
    for row in scores["rows"]:
        d = RUN / "generation" / row["group"] / row["task"]
        if (d / "terminal.json").exists():
            observations.setdefault(row["task"], {})[row["group"]] = handoffs(d)
    return dict(
        scores=scores,
        observations=observations,
        caveat="A new digest or test tuple does not prove incremental information. Presentation alone does not establish use. Review these event IDs before attribution.",
    )


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
