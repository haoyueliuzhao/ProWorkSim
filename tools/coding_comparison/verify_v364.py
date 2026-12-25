"""Retrospective evidence audit of the frozen v364 online regression. No model access."""

from collections import Counter
from pathlib import Path
import hashlib
import json
import sys


ART = Path(__file__).resolve().parents[2] / "artifacts/local-v364"


def read(p):
    return json.loads(p.read_bytes())


def tool_surface(folder):
    """Count what actually reached requests, independent of the controller's intent."""
    seen = Counter()
    for f in (folder / "calls").glob("*/*/request.json"):
        actor = f.parents[1].name
        request = read(f)
        if actor == "OSA":
            seen["osa"] += 1
            tools = request.get("tools", [])
            seen["outcome_field_offered"] += int("expected_observation" in json.dumps(tools))
            state = json.loads(request["messages"][1]["content"])
            board = state.get("verification", {})
        else:
            text = request["messages"][-1]["content"]
            if not isinstance(text, str) or not text.startswith("CURRENT ORGANIZATION\n"):
                continue
            seen["workers"] += 1
            state = json.loads(text.split("\n", 3)[2])
            seen["team_work_exposed"] += int("team_work" in state)
            board = state.get("verification_feedback", {})
            if actor == "A":
                seen["owner_with_history"] += int(
                    any(not v["current"] for v in board.get("candidates", []))
                )
            if state.get("candidate_review"):
                target = state["candidate_review"]
                local = json.loads(request["messages"][-2]["content"].split("\n", 1)[1])
                available = local.get("review_targets", {}).get(target["finding"], {}).get("tree")
                seen["current_candidate_prompts"] += 1
                seen["available_in_sdk"] += int(available == target["tree"])
        seen["with_suggested_targets_" + actor] += int(
            any(r.get("available") for r in board.get("blocked_attempts", []))
        )
        seen["with_repeat_alert_" + actor] += int(bool(board.get("repeat_alerts")))
        seen["with_contrasting_checks_" + actor] += int(bool(board.get("contrasting_checks")))
    return dict(seen)


def audit(root, row):
    iid, arm = row["instance"], row["arm"]
    d = root / "generation" / arm / iid
    events = read(d / "timeline.json")
    term = read(d / "terminal.json")
    prediction = read(d / "prediction.json")
    assert term["tokens"] == row["usage"]["total"] <= 5_000_000
    assert row["balanced"] and row["delivery"] == term["finished"]
    assert row["usage"]["inputs"] + row["usage"]["outputs"] == term["tokens"]
    checks = []
    candidates = []
    review_status = {}
    imports = {}
    by_owner = []
    for e in events:
        kind = e["event_type"]
        k = e["event_id"]
        if kind == "produced" and e["actor"] == "A":
            candidates.append(dict(event=k, tree=e["project_version"]))
        if kind == "send" and e["actor"] == "A" and e["has_patch"]:
            by_owner.append(e["finding"])
        if kind == "review_import":
            imports[e["target"]] = dict(
                member=e["actor"], tree=e["project_version"], status=e["status"], event=k
            )
        if kind not in {"artifact_review", "check_result"}:
            continue
        r = e.get("result", e)
        valid = r["status"] in ("failed", "passed") and (r.get("tests") or 0) > 0
        check = dict(
            event=k,
            actor=e["actor"],
            tree=e["project_version"],
            target=r.get("test_target") if kind == "check_result" else r.get("target"),
            status=r["status"],
            tests=r.get("tests"),
            counted=valid,
            final_tree=term["tree"] == e["project_version"],
            method=r.get("method"),
            module=(r.get("load_failure") or {}).get("module"),
            available=r.get("available", []),
        )
        if kind == "artifact_review":
            check["finding"] = e["target"]
            review_status.setdefault(e["target"], []).append(k)
        checks.append(check)
    receipt = {
        f: dict(imports.get(f, {}), review_events=review_status.get(f, [])) for f in by_owner
    }
    report_files = list((root / "scores" / arm / iid).rglob("report.json"))
    outcomes = {}
    if report_files:
        outcome = read(report_files[0])[iid]
        assert row["code"] == outcome["resolved"]
        outcomes = {
            k: dict(passed=len(v["success"]), failed=v["failure"])
            for k, v in outcome["tests_status"].items()
            if k in {"PASS_TO_PASS", "FAIL_TO_PASS"}
        }
    return dict(
        official=outcomes,
        termination=term["termination"],
        delivery_status=term["delivery_status"],
        unread=term["unread"],
        final_tree=term["tree"],
        patch_sha256=hashlib.sha256(prediction["model_patch"].encode()).hexdigest(),
        seconds=read(d / "arm.json")["seconds"],
        actions=Counter(e["actor"] for e in events if e["event_type"] == "action"),
        candidates=candidates,
        test_statuses=Counter(c["status"] for c in checks),
        checks=[
            c for c in checks if c["counted"] or c.get("finding") or c["available"] or c["module"]
        ],
        owner_publications=receipt,
        surface=tool_surface(d),
        stale_closures=sum(
            e.get("reason") == "input_rebound"
            for e in events
            if e["event_type"] == "assignment_result"
        ),
        rejections=[
            e["event_id"]
            for e in events
            if e["event_type"] == "organization_result" and e["status"] == "rejected"
        ],
        repeated_search_events=[
            e["event_id"] for e in events if e["event_type"] == "repeated_no_progress"
        ],
    )


def main(data):
    root = data / "runs/local-v364"
    plan = read(ART / "protocol.json")
    results = read(root / "metrics.json")
    old = read(data / "runs/local-v363/metrics.json")
    previous = {(r["instance"], r["arm"]): r for r in old["rows"]}
    assert (
        len(results["rows"]) == 9
        and [[r["instance"], r["arm"]] for r in results["rows"]] == plan["jobs"]
    )
    for row in results["rows"]:
        prior = previous[row["instance"], row["arm"]]
        row["prior"] = {k: prior[k] for k in ("code", "delivery", "success", "usage")}
        row["audit"] = audit(root, row)
    (ART / "online.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    print(results["summary"], results["paired"])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
