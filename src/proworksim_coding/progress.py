"""Bounded views of public event history. No private transcripts or grader records."""

from collections import Counter
from . import closure


def receipt(t, member, package, reason):
    rows = [e for e in t.events if e["actor"] == member and e.get("work_package") == package]
    work = t.work[package]
    hand = closure.handoff(t, member, package)
    actions = Counter()
    paths = []
    errors = []
    failures = []
    outputs = []
    for e in rows:
        kind = e["event_type"]
        if kind == "action":
            actions.update(e.get("tools", []))
            if any(x not in (None, 0) for x in e.get("exit_codes", [])):
                errors.append([e["event_id"], "nonzero_exit"])
        if kind == "artifact_checkpoint" and e["status"] == "created":
            paths.extend(e.get("paths", []))
        if kind == "execution_incident" or (
            kind == "public_test_arguments" and e["status"] == "rejected"
        ):
            errors.append([e["event_id"], e["status"]])
        if kind in ("check_result", "artifact_review"):
            row = closure.receipt(e, t.task["base_tree"])
            if row and row["status"] == "failed":
                failures.append(row["event"])
            if not row:
                errors.append([e["event_id"], e["status"]])
        if kind == "send" and e["target"] == "A":
            outputs.append(
                dict(
                    id=e["finding"],
                    mode=e.get("mode"),
                    presented=bool(t.messages[e["finding"]].get("seen")),
                )
            )
    v = t.registry["latest"].get(member)
    if v and t.registry["items"][v]["tree"] != t.current[member]:
        v = None
    hand.update(
        reason=reason,
        objective=work["definition"]["objective"][:180],
        expected=work["expected"][:140],
        tree=t.current[member],
        snapshot=v,
        tools=dict(actions),
        edited_paths=list(dict.fromkeys(paths))[-5:],
        errors=errors[-3:],
        failed_observations=failures[-3:],
        materials=outputs[-4:],
        unresolved="Not certified. Check scope and version before relying on this record.",
    )
    return hand


def view(t, members, board):
    """Recompute progress and unverified dependencies from events at the decision boundary."""
    signals = set()
    if board["open_failures"]:
        signals.add(
            "regression"
            if any(row["signal"] == "passed_to_failed" for row in board["open_failures"])
            else "blocked"
        )
    if t.current["A"] != t.task["base_tree"]:
        signals.add("new_candidate")
    active = {}
    for m, item in members.items():
        if m in t.parked:
            continue
        p = item["progress"]
        if p.get("blocker"):
            signals.add("blocked")
        if p.get("repeat_inputs"):
            signals.add("repeated_check")
        if p.get("review_gap"):
            signals.add("unreturned")
        active[m] = dict(
            work=t.package[m],
            evidence=p.get("last_check"),
            new_source=p["own_edit"],
            report=p.get("report_event"),
            blocked=p.get("blocker"),
        )
    applied = next(
        (
            e
            for e in reversed(t.events)
            if e["event_type"] == "artifact_checkpoint"
            and e["actor"] == "A"
            and e["status"] == "applied"
        ),
        None,
    )
    if applied and not any(row["event"] > applied["event_id"] for row in board["current_checks"]):
        signals.add("applied_unverified")

    return dict(
        signals=sorted(signals),
        active=active,
        last_adoption=applied
        and dict(
            event=applied["event_id"],
            finding=applied.get("finding"),
            tree=applied["project_version"],
        ),
        pending=[k for k, v in t.messages.items() if v["recipient"] == "A" and not v.get("seen")][
            -4:
        ],
    )


def dependencies(events, base, final):
    """Strong observable subset: peer failure on owner's candidate, presented, changed and retested."""
    checks = []
    for e in events:
        if e["event_type"] in ("check_result", "artifact_review"):
            row = closure.receipt(e, base)
            if row and row["input_id"]:
                checks.append((e, row))

    def identity(row):
        return row["input_id"], row["target"], row.get("probe_blob")

    seen = set()
    for e, row in checks:
        if (
            e["event_type"] != "artifact_review"
            or "A" not in e.get("audience", [])
            or e["actor"] == "A"
            or row["status"] != "failed"
        ):
            continue
        key = (row["tree"], identity(row))
        if key in seen:
            continue
        seen.add(key)
        n = row["event"]
        received = next(
            (
                a["event_id"]
                for a in events[n:]
                if a["event_type"] == "context_presented"
                and a["actor"] == "A"
                and "E" + str(n) in a.get("visible_evidence_ids", [])
            ),
            None,
        )
        edited = (
            next(
                (
                    a["event_id"]
                    for a in events[received:]
                    if a["actor"] == "A"
                    and a["event_type"] == "produced"
                    and a["project_version"] not in (row["tree"], base)
                ),
                None,
            )
            if received
            else None
        )
        later = [
            x
            for ev, x in checks
            if edited
            and x["event"] > edited
            and identity(x) == identity(row)
            and x["tree"] not in (row["tree"], base)
            and (x["by"] == "A" or "A" in ev.get("audience", []))
        ]
        confirmations = [x for x in later if x["tree"] == final]
        yield dict(
            failure=n,
            presented=received,
            changed=edited,
            first_pass=next((x["event"] for x in later if x["status"] == "passed"), None),
            final_check=confirmations[-1]["status"] if confirmations else None,
        )
