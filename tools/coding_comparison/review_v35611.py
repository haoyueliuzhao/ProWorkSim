"""Compare the original panel and one separately identified continuation. No model calls."""

from collections import Counter
import json

from audit_v35611 import RUN, load, report
from measure_v356 import outcomes

IID = "django__django-11749"


def reassigned(d, rows):
    events = load(d / "timeline.json")
    requests = {
        load(f)["id"]: f.with_name("request.json") for f in d.glob("calls/OSA/*/response.json")
    }
    for row in rows:
        event = events[row["source"] - 1]
        choice = events[event["source_event"] - 1]
        state = json.loads(load(requests[choice["request"]])["messages"][1]["content"])
        after = [
            e
            for e in events
            if e["organization_version"] == row["version"] and e["event_id"] > row["source"]
        ]
        actions = [e for e in after if e["actor"] == "B" and e["event_type"] == "action"]
        yield dict(
            **row,
            decision=choice["event_id"],
            request_budget=state["remaining_team_tokens"],
            gap=choice["arguments"]["gap"],
            owner_tree=state["owner_tree"],
            owner_final=load(d / "terminal.json")["tree"],
            partner_actions=[e["event_id"] for e in actions],
            partner_tokens=sum(e["tokens"] for e in actions),
            invalid_targets=[
                e["event_id"]
                for e in after
                if e["actor"] == "B"
                and e["event_type"] in ("check_result", "artifact_review")
                and e["status"] == "invalid_target"
            ],
        )


def summary():
    original = report()
    scores = original["scores"]
    assigned = []
    tests = Counter()
    for row in scores["rows"]:
        task, k = row["task"], row["group"]
        d = RUN / "generation" / k / task
        if k == "D" and row["reassigned"]:
            assigned.extend(
                dict(task=task, **r)
                for r in reassigned(d, original["observations"][task][k]["assignments"])
            )
        for e in load(d / "timeline.json"):
            if e["event_type"] == "public_test_arguments":
                tests["arguments_" + e["status"]] += 1
                tests["find"] += int(e.get("mode") == "find")
                tests["capped"] += int(int(e.get("requested_seconds", 0)) > e.get("seconds", 90))
            if e["event_type"] == "artifact_review" or (
                e["event_type"] == "check_result"
                and e.get("method") in ("compare", "run", "selection")
            ):
                tests[e["status"]] += 1
    diagnostic = load(
        RUN.parent
        / "coding-baselines-25-20261130/scores/local-v356r11-snapshot/S"
        / IID
        / "score.json"
    )
    data = dict(
        original=scores,
        assignments=assigned,
        original_public_tests=tests,
        snapshot_code=diagnostic["resolved"],
        snapshot_delivery=False,
    )
    root = RUN.parent / "local-v356r11c"
    d = root / "generation/S" / IID
    term = load(d / "terminal.json")
    if term:
        boundary = load(d / "boundary.json")
        grade = load(root / "scores/S" / IID / "score.json")
        used = sum(load(f)["usage"]["total_tokens"] for f in d.glob("calls/A/*/response.json"))
        assert term["tokens"] == boundary["charged"] + used <= 5_000_000
        data["continuation"] = dict(
            **outcomes(term, grade),
            boundary=boundary,
            additional_tokens=used,
            total_tokens=term["tokens"],
            tree=term["tree"],
            termination=term["termination"],
        )
        if type(grade.get("resolved")) is bool:
            combined = {}
            for g in "SFD":
                cells = {}
                for r in scores["rows"]:
                    if r["group"] != g:
                        continue
                    if (g, r["task"]) == ("S", IID):
                        assert r["code"] is None and r["tokens"] == boundary["charged"]
                        r = dict(r, **outcomes(term, grade), tokens=term["tokens"])
                    assert type(r["code"]) is bool and type(r["success"]) is bool
                    cells[r["task"]] = dict(
                        code=r["code"], success=r["success"], tokens=r["tokens"]
                    )
                assert len(cells) == 8
                combined[g] = dict(
                    code=sum(c["code"] for c in cells.values()),
                    correct_delivery=sum(c["success"] for c in cells.values()),
                    tokens=sum(c["tokens"] for c in cells.values()),
                    cells=cells,
                )
            data["with_continuation"] = combined
    return data


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2, ensure_ascii=False))
