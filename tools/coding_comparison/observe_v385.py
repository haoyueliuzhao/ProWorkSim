"""Join immutable request receipts, assignment lineages and official results. Never infer use from sending."""

import json
from collections import Counter
from native_v385 import ART, RUN, read, r
from evidence_v376 import actual_requests, join
from proworksim_coding.decision_contract import digest

CACHE = r.CODE / "runs/v385"
LABELS = {"new", "corroboration", "repeat", "contradiction", "invalid", "unknown"}


def investigate(events, requests, term):
    # Map the older readout field only in a local copy, not the event history.
    projection = [
        dict(e, matched_ids=e.get("advice_eligible", []))
        if e["event_type"] == "decision_window"
        else e
        for e in events
    ]
    base = join(projection, requests, term)
    bound = {}
    for e in events:
        if e["event_type"] == "pool_work":
            bound[e["assignment"]] = dict(
                actor=e["target"],
                gap=e["gap_id"],
                question=e["question"],
                path=e["investigation_path"],
                target=e["target_version"],
                decision=e["source_event"],
                expected=e["expected_evidence"],
                start=e["event_id"],
            )
    for work, v in bound.items():
        own = [e for e in events if e["work_package"] == work and e["actor"] == v["actor"]]
        v["actions"] = [e["event_id"] for e in own if e["event_type"] == "action"]
        v["inspections"] = [
            e["event_id"] for e in own if e["event_type"] == "independent_inspection"
        ]
        v["results"] = [e["status"] for e in own if e["event_type"] == "assignment_result"]
        v["complete"] = bool(
            v["actions"] and set(v["results"]) & {"reported", "artifact_only", "no_new_evidence"}
        )
    for f in base["findings"]:
        eid = f["event"]
        rec = events[eid - 1]
        # Link evidence use to this particular reference, not any later edit.
        f["claim"] = rec.get("claim", "")[:400]
        f["claimed_use"] = [
            e["event_id"]
            for e in events[eid:]
            if e["event_type"] == "reported_reply"
            and e["actor"] == "A"
            and e["target"] == f["ref"]
            and e.get("disposition") == "adopted"
        ]
        f["version_tests"] = [
            e["event_id"]
            for e in events[eid:]
            if e["actor"] == "A"
            and e["project_version"] == term["tree"]
            and e["event_type"] in ("check_result", "terminal_test", "verified")
            and e.get("status") in ("passed", "failed", "current")
            and (e.get("tests") or e.get("collected_cases") or 0) > 0
        ]
        f["independent_start"] = bool(f["private_inspections"] and not f["prior_peer_material"])
    base["assigned"] = bound
    return base


def trace(d, arm):
    events = read(d / "timeline.json")
    term = read(d / "terminal.json")
    req = actual_requests(d)
    assert term["tokens"] == sum(v["usage"] for v in req.values())
    allowed = {c["id"] for c in read(ART / "astra.json")}
    decisions = {e["request"]: e for e in events if e["event_type"] == "partner_decision"}
    for p in d.glob("calls/OSA/*/response.json"):
        e = decisions[read(p)["id"]]
        wire = read(p.with_name("request.json"))
        snap = read(p.with_name("prompt.json"))
        assert e["team_id"] == snap["run_id"] and e["graph_version"] == e["organization_version"]
        assert e["prompt_hash"] == digest(wire["messages"]) and e["menu_hash"] == digest(
            wire["tools"]
        )
        assert (
            wire["temperature"] == 0
            and wire["cache_salt"]
            and wire["seed"] == e["decoding"]["seed"]
        )
        assert arm == "D+A" or not e["experience_ids"]
        assert set(e["experience_ids"]) <= allowed
    if arm == "S":
        assert not decisions and not any(e["actor"] in ("B", "C", "D") for e in events)
    return investigate(events, req, term)


def reviewed(data, labels):
    """Judgments are per distinct atomic observation; unknown is not a negative label."""
    findings = {f["ref"]: f for f in data["findings"]}
    c = Counter()
    c["completed"] = sum(v["complete"] for v in data["assigned"].values())
    used = set()
    for item in labels:
        assert item["kind"] in LABELS and item["reason"] and item["refs"]
        fs = [findings[k] for k in item["refs"]]
        assert not used.intersection(item["refs"])
        used.update(item["refs"])
        c[item["kind"]] += 1
        if item["kind"] not in ("new", "corroboration", "contradiction") or not item["supported"]:
            continue
        c["valid"] += 1
        c["independent"] += bool(
            item["independent"]
            and any(
                f["independent_start"] and data["assigned"].get(f["assignment"], {}).get("complete")
                for f in fs
            )
        )
        displayed = [f for f in fs if f["presented"]]
        if not displayed:
            continue
        c["presented"] += 1
        adoption = [n for f in displayed for n in f["applied"] if n > f["presented"]]
        if item.get("confirmed_use"):
            proof = item["confirmed_use"]
            assert proof in data["owner_actions"] and proof > min(f["presented"] for f in displayed)
            adoption.append(proof)
        if not adoption:
            continue
        c["adopted"] += 1
        c["verified"] += any(
            item.get("verification") in f["version_tests"] and item["verification"] > min(adoption)
            for f in displayed
        )
    return c


def collect():
    cfg = read(ART / "pilot.json")
    CACHE.mkdir(exist_ok=True, parents=True)
    result = {}
    for iid, arm in cfg["jobs"]:
        group = arm.split("-")[0]
        name = cfg["pro"][iid]["code"] + "-" + group
        d = RUN / "generation" / arm / iid
        out = RUN / "scores" / arm / iid / "score.json"
        dest = CACHE / (name + ".json")
        if not (d / "arm.json").exists():
            continue
        if not dest.exists():
            data = trace(d, group)
            data["owner_actions"] = [
                e["event_id"]
                for e in read(d / "timeline.json")
                if e["event_type"] == "action" and e["actor"] == "A"
            ]
            r.write(dest, data)
        data = read(dest)
        score = read(out) if out.exists() else None
        passed = score["resolved"] if score and score["parsed"] else None
        labels = CACHE / (name + "-review.json")
        result[name] = dict(
            seconds=read(d / "arm.json")["seconds"],
            tokens=data["tokens"],
            submitted=data["explicit"] and data["submitted"],
            code=passed,
            correct=(
                passed
                and data["submitted"]
                and data["explicit"]
                and not read(d / "terminal.json")["empty_candidate"]
            )
            if passed is not None
            else None,
            assigned=len(data["assigned"]),
            acted=sum(bool(v["actions"]) for v in data["assigned"].values()),
            completed=sum(v["complete"] for v in data["assigned"].values()),
            displayed=sum(bool(z["displayed"]) for z in data["decisions"]),
            decisions=len(data["decisions"]),
            review=reviewed(data, read(labels)) if labels.exists() else None,
        )
    r.write(CACHE / "summary.json", result)
    print("finished", len(result), "graded", sum(x["code"] is not None for x in result.values()))
    return result


if __name__ == "__main__":
    collect()
