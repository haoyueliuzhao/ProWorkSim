"""Post-run audit. No score or hidden material enters the generation process."""

from collections import Counter
from pathlib import Path
import json
import sys
from measure_v351 import load
from measure_v356 import outcomes


def report(root, plan, *, publish=False):
    from proworksim_coding.actor import public_task
    from proworksim_coding.linked_views import build
    from proworksim_coding.experience import traces

    panel = Path(__file__).resolve().parents[2] / plan["panel"]
    rows = []
    for iid, arm in plan["jobs"]:
        d = root / "generation" / arm / iid
        term = load(d / "terminal.json")
        grade = load(root / "scores" / arm / iid / "score.json")
        totals = Counter()
        for response in d.glob("calls/*/*/response.json"):
            try:
                u = load(response).get("usage")
            except ValueError:
                continue
            if u:
                totals.update(
                    tokens=u["total_tokens"],
                    inputs=u["prompt_tokens"],
                    outputs=u["completion_tokens"],
                    requests=1,
                )
                totals[response.parents[1].name] += u["total_tokens"]
        events = load(d / "timeline.json") or []
        reg = load(d / "organization.json").get("registry", {})
        info = outcomes(term, grade)
        decisions = [e for e in events if e["event_type"] == "partner_decision"]
        first = [e for e in decisions if e.get("attempt", 1) == 1]
        results = [e for e in events if e["event_type"] == "organization_result"]
        views = build(public_task(panel, iid), events, reg, outcome=info) if term else None
        if publish and views:
            # Keep both historical and structured exports separate from raw run files.
            path = root / "audit" / arm / iid
            path.mkdir(parents=True, exist_ok=True)
            (path / "views.json").write_text(json.dumps(views))
            records = traces(f"{root.name}/{arm}/{iid}", iid, events, term, reg, info["code"])
            (path / "decisions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
        changes = []
        for event in events:
            if event["event_type"] not in ("partner_reassigned", "input_binding"):
                continue
            later = [
                e
                for e in events[event["event_id"] :]
                if e["organization_version"] == event["organization_version"] and e["actor"] == "B"
            ]
            provided = next((e for e in later if e["event_type"] == "assignment_presented"), None)
            returned = [
                reg.get("receipts", {}).get(e["finding"], {})
                for e in later
                if e["event_type"] == "send"
            ]
            checks = [e for e in later if e["event_type"] == "artifact_review"]
            changes.append(
                dict(
                    event=event["event_id"],
                    version=event["organization_version"],
                    item=event.get("item"),
                    presented=provided is not None,
                    readable=list(provided.get("available") or {}) if provided else None,
                    review_counted=sum(
                        bool(e["result"].get("tests")) and e["status"] in ("passed", "failed")
                        for e in checks
                    ),
                    published=len(returned),
                    owner_saw=sum(bool(r.get("seen")) for r in returned),
                    owner_applied=sum(bool(r.get("applied")) for r in returned),
                    caused_fix=None,
                )
            )
        rows.append(
            dict(
                task=iid,
                arm=arm,
                **info,
                called=bool(totals),
                terminal=bool(term),
                usage=totals,
                tokens_match=term.get("tokens") == totals["tokens"] if term else None,
                first_legal=sum(e["status"] == "accepted" for e in first),
                first_calls=len(first),
                retry_calls=sum(e.get("attempt", 1) == 2 for e in decisions),
                retries_accepted=sum(
                    e.get("attempt", 1) == 2 and e["status"] == "accepted" for e in decisions
                ),
                protected_choices=[
                    e["status"] for e in events if e["event_type"] == "delivery_choice"
                ],
                recovery=Counter(
                    op
                    for e in events
                    for op in e.get("interventions", [])
                    if isinstance(op, str) and op.startswith("terminal_")
                ),
                choices=Counter(e["operation"] for e in decisions if e["status"] == "accepted"),
                executed=Counter(e.get("operation", e["status"]) for e in results),
                repeats=len(views["evidence"]["duplicate_runs"]) if views else None,
                blocked=sum(
                    e["event_type"] in ("artifact_review", "check_result")
                    and e["status"]
                    in (
                        "invalid_target",
                        "not_run",
                        "no_cases",
                        "runner_error",
                        "timeout",
                    )
                    for e in events
                ),
                changes=changes,
            )
        )
    groups = {}
    for arm in plan["arms"]:
        part = [r for r in rows if r["arm"] == arm]
        n = sum(r["success"] is True for r in part)
        total = sum(r["usage"]["tokens"] for r in part)
        groups[arm] = dict(
            planned=len(part),
            called=sum(r["called"] for r in part),
            terminal=sum(r["terminal"] for r in part),
            scored=sum(r["code"] is not None for r in part),
            code=sum(r["code"] is True for r in part),
            delivered=n,
            tokens=total,
            mean_completed_tokens=(total / len(part) if all(r["terminal"] for r in part) else None),
            tokens_per_success=total / n if n else None,
        )
    pairs = {}
    for arm in plan["arms"]:
        if arm == "D":
            continue
        delta = []
        for task in plan["tasks"]:
            data = {
                r["arm"]: int(r["success"])
                for r in rows
                if r["task"] == task
                and r["terminal"]
                and r["code"] is not None
                and r["success"] is not None
            }
            if arm in data and "D" in data:
                delta.append(data["D"] - data[arm])
        pairs["D-" + arm] = dict(
            n=len(delta),
            wins=delta.count(1),
            losses=delta.count(-1),
            ties=delta.count(0),
            net=sum(delta),
        )
    return dict(groups=groups, pairs=pairs, rows=rows)


if __name__ == "__main__":
    code = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(code / "src"))
    for k in ("a", "b"):
        plan = load(code / f"artifacts/local-v358/{k}.json")
        root = code.parent / "ProWorkSim/runs" / ("local-v358" + k)
        if root.exists() and plan:
            data = report(root, plan)
            print(k, data["groups"], data["pairs"])
