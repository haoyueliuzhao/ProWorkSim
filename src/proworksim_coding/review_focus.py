"""Bounded, prefix-only evidence for existing v358 decision and worker requests."""

from .evidence import check_feedback


def receipt_kind(event, base, tree):
    """A difference in suite outcome does not certify issue coverage or causality."""
    r = event.get("result", event)
    if event["project_version"] != tree or r.get("tree", tree) != tree:
        return "other_version"
    feedback = check_feedback(dict(r, tree=tree))
    if not feedback["counted"]:
        return "uncounted"
    ref = r.get("reference") or {}
    if ref.get("tree") != base or feedback["different_status"] is None:
        return "single_run"
    if not feedback["different_status"]:
        return "same_status"
    return "fail_to_pass" if r["status"] == "passed" else "pass_to_fail"


def checks(events, base, tree, member, *, before=None):
    """Deduplicate across assignments and republications of identical content."""
    seen = set()
    current = {}
    kinds = {}
    repeats = 0
    last = None
    for e in events:
        if before is not None and e["event_id"] >= before:
            break
        if e["actor"] != member or e["event_type"] not in ("check_result", "artifact_review"):
            continue
        r = e.get("result", e)
        kind = receipt_kind(e, base, tree)
        if kind in ("other_version", "uncounted"):
            continue
        # A hashed invocation identifies a terminal command without exposing its text.
        invocation = r.get("invocation") or r.get("test_target") or r.get("target") or e["event_id"]
        key = (invocation, kind, r["status"], r["tests"], (r.get("reference") or {}).get("tests"))
        if kind in ("same_status", "fail_to_pass", "pass_to_fail"):
            current[invocation] = kind
        if key in seen:
            repeats += 1
            continue
        seen.add(key)
        kinds[kind] = e["event_id"]
        last = dict(event=e["event_id"], kind=kind, status=r["status"], cases=r["tests"])
    return dict(
        possible_regression="pass_to_fail" in current.values(),
        distinct=len(seen),
        repeats=repeats,
        latest_distinct=last,
        examples=kinds,
    )


def report_basis(events, base, tree, sent):
    """Show only records available at publication. No automatic claim-to-test link."""
    e = events[sent - 1]
    earlier = checks(events, base, tree, "B", before=sent) if tree != base else None
    return dict(
        claim_event=sent,
        sender_on_current_tree=e["project_version"] == tree,
        peer_candidate_check_before_report=earlier["latest_distinct"] if earlier else None,
        claim_verified_by_receipt="unknown",
    )


def assessment(events, base, tree):
    """Recompute on the current owner version. No outcome, private text or later events."""
    # A change of work ID or another transfer of the same tree does not reset the window.
    start = next(
        (
            e["event_id"]
            for e in reversed(events)
            if e["event_type"] == "produced" and e["actor"] == "A" and e["project_version"] == tree
        ),
        0,
    )
    recent = events[start:]
    work = []
    for e in recent:
        if e["event_type"] != "partner_reassigned" or e["status"] != "scheduled":
            continue
        decision = events[e["source_event"] - 1]
        args = decision.get("arguments", {})
        work.append(dict(at=e["event_id"], question=args.get("objective", "")[:240]))
    owner = checks(events, base, tree, "A")
    peer = checks(events, base, tree, "B")
    tokens = sum(
        e.get("tokens", 0) for e in recent if e["event_type"] == "action" and e["actor"] == "B"
    )
    last = peer["latest_distinct"]
    changes = sum(w["at"] > (last["event"] if last else start) for w in work)
    if owner["possible_regression"] or peer["possible_regression"]:
        cue = "inspect_possible_regression"
    elif changes >= 2 or (peer["repeats"] and changes):
        cue = "reconsider_repetition"
    elif tree != base and not last:
        cue = "no_counted_peer_check"
    else:
        cue = "weigh_remaining_gap"
    return dict(
        owner_version=tree,
        owner_changed=tree != base,
        owner_checks=owner,
        peer_checks=peer,
        partner_tokens_since_version=tokens,
        latest_reassignments=work[-3:],
        reassignments_without_subsequent_distinct_peer_check=changes,
        cue=cue,
    )
