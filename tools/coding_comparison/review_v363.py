"""Offline only. Trace candidate contributions without automatically crediting a message."""

import json
from collections import Counter
from pathlib import Path
import argparse


def worksheet(events, receipts):
    """A row is one opportunity, including investigations with no handoff."""
    for start in events:
        m = start["actor"]
        if start["event_type"] != "assigned" or m == "A":
            continue
        key = start["work_package"]
        own = [e for e in events if e["work_package"] == key and e["actor"] == m]
        transfers = [e for e in own if e["event_type"] == "send" and e["target"] == "A"]
        exposure = [
            e
            for e in events
            if e["actor"] == m
            and e["event_type"] in ("presented", "attachment_presented", "review_presented")
        ]
        result = next((e for e in own if e["event_type"] == "assignment_result"), {})
        opportunities = []
        for e in transfers:
            f = e["finding"]
            r = receipts[f]
            visible = r.get("seen")
            if visible:
                assert events[visible - 1]["actor"] == "A" and events[visible - 1]["target"] == f
            opportunities.append(
                dict(
                    finding=f,
                    send=e["event_id"],
                    mode=e["mode"],
                    version=e["project_version"],
                    artifact=e["artifact"],
                    claim=e.get("claim"),
                    presented=visible,
                    earlier_peer_access=[
                        x["event_id"] for x in exposure if x["event_id"] < e["event_id"]
                    ],
                    reply=[
                        a["event_id"]
                        for a in events
                        if a["actor"] == "A" and a.get("reply_to") == f
                    ],
                    following_owner_events=[
                        a["event_id"]
                        for a in events[visible or len(events) :]
                        if a["actor"] == "A"
                        and a["event_type"]
                        in ("produced", "check_result", "artifact_review", "action")
                    ][:8],
                    reported_use=r["reported_use"],
                    applied=r["applied"],
                    integrated=r["integrated"],
                    tested_on_export=r["tested_on_export"],
                )
            )
        yield dict(
            possible_owner_events=[
                e["event_id"]
                for e in events
                if e["actor"] == "A"
                and e["event_type"]
                in (
                    "action",
                    "produced",
                    "check_result",
                    "artifact_review",
                    "reported_reply",
                    "tree_match",
                )
            ],
            member=m,
            assignment=key,
            question=start["definition"],
            source=start["event_id"],
            end=result.get("reason"),
            status=result.get("status", "not_observed"),
            owner_prior=[
                e["event_id"]
                for e in events[: start["event_id"] - 1]
                if e["actor"] == "A" and e["event_type"] in ("action", "check_result", "produced")
            ][-6:],
            inspection=[e["event_id"] for e in own if e["event_type"] == "independent_inspection"],
            evidence=[
                e["event_id"]
                for e in own
                if e["event_type"]
                in ("execution_incident", "artifact_review", "check_result", "produced")
            ],
            returns=opportunities,
        )


def rates(rows, judgments):
    """A reviewer may split separate findings from one assignment, or deduplicate repeats."""
    index = {(r["instance"], r["arm"], r["assignment"]): r for r in rows}
    seen = set()
    counts = Counter()
    for decision in judgments:
        row = index[decision["instance"], decision["arm"], decision["assignment"]]
        ident = decision["instance"], decision["arm"], decision["fact"]
        if not decision["fact"] or ident in seen or not decision["basis"]:
            raise ValueError("Need unique factual observation and evidence references")
        seen.add(ident)
        sent = [x for x in row["returns"] if x["finding"] in decision["findings"]]
        if len(sent) != len(set(decision["findings"])):
            raise ValueError("unknown finding")
        if type(decision["new_independent"]) is not bool or (
            decision["valid"] is not None and type(decision["valid"]) is not bool
        ):
            raise ValueError("Use explicit judgements")
        for key in ("use_event", "change_event"):
            n = decision[key]
            if n is not None and (type(n) is not int or n not in row["possible_owner_events"]):
                raise ValueError("missing owner event")
        if not decision["new_independent"]:
            continue
        counts["independent"] += 1
        if decision["valid"] is None:
            counts["unresolved_validity"] += 1
        if decision["valid"] is not True:
            continue
        counts["valid"] += 1
        arrivals = [x["presented"] for x in sent if x["presented"]]
        if not arrivals:
            if decision["use_event"] or decision["change_event"]:
                raise ValueError("missing presentation")
            continue
        counts["arrived"] += 1
        if not decision["use_event"]:
            if decision["change_event"]:
                raise ValueError("missing use")
            continue
        if decision["use_event"] < min(arrivals):
            raise ValueError("use before arrival")
        counts["used"] += 1
        if not decision["change_event"]:
            continue
        if decision["change_event"] < decision["use_event"]:
            raise ValueError("change before use")
        counts["changed"] += 1
        counts["passed"] += row["official"] is True
        counts["score_unknown"] += row["official"] is None

    def ratio(k, d):
        return [counts[k], d, counts[k] / d if d else None]

    return dict(
        counts=dict(counts),
        validity=ratio("valid", counts["independent"] - counts["unresolved_validity"]),
        arrival=ratio("arrived", counts["valid"]),
        use=ratio("used", counts["arrived"]),
        conversion=ratio("changed", counts["used"]),
        associated_pass=ratio("passed", counts["changed"] - counts["score_unknown"]),
    )


def collect(root):
    for arm in ("D", "F3"):
        for path in sorted((root / "generation" / arm).glob("*/organization.json")):
            d = path.parent
            grade = root / "scores" / arm / d.name / "score.json"
            score = json.loads(grade.read_bytes()).get("resolved") if grade.exists() else None
            for row in worksheet(
                json.loads((d / "timeline.json").read_bytes()),
                json.loads(path.read_bytes())["registry"]["receipts"],
            ):
                yield dict(instance=d.name, arm=arm, official=score, **row)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--judgments", type=Path)
    args = ap.parse_args()
    rows = list(collect(args.root))
    if args.judgments:
        data = json.loads(args.judgments.read_bytes())
        print(
            json.dumps(
                {arm: rates(rows, [d for d in data if d["arm"] == arm]) for arm in ("D", "F3")},
                indent=2,
            )
        )
    else:
        for row in rows:
            row.pop("official")
            print(json.dumps(row, ensure_ascii=False))
