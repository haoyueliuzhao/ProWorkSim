"""Passive candidates from frozen public obligation, organization and version evidence."""

from .software_experience_applicability import signals
from .software_organization_experience import identity


def observe(state, *, activity=None, previous_activity=None):
    cv = state["project_graph"].get("candidate_validation") or {}
    check = cv.get("exact_final_test") or {}
    scoped = []
    for entry in signals(state):
        if entry["kind"] == "contradictory_verification" and (
            not check.get("source_reference") or check["source_reference"] != cv.get("source_reference")
        ):
            continue
        if entry["kind"] == "wrong_review_version" and check.get("tree_hash") and check["tree_hash"] == cv.get("tree_hash"):
            continue
        scoped.append(entry)
    current = activity or {}
    previous = previous_activity or {}
    work = state["organization_graph"]["work"]

    def flag(kind, scope, receipts, claim, falsifier):
        scoped.append(
            dict(
                kind=kind,
                scope=scope,
                path="native_activity_receipts",
                source_id=identity(receipts),
                fact=claim,
                alternative=falsifier,
                intervention="UNASSESSED",
            )
        )

    for task, claims in current.get("exclusive_ownership_receipts", {}).items():
        if task not in work or work[task].get("completed"):
            continue
        active = [
            c
            for c in claims
            if c.get("active") is True
            and c.get("exclusive") is True
            and c.get("sequence")
            and c.get("member")
            and c.get("organization_version") == state["organization_graph"]["version"]
        ]
        if len({c["member"] for c in active}) > 1:
            flag(
                "duplicate_ownership",
                task,
                active,
                "Two live exclusive claims on one obligation at one organization version.",
                "A stale claim, support role or shared scope without exclusive ownership is insufficient.",
            )
    for task, right in current.get("obligation_activity", {}).items():
        left = previous.get("obligation_activity", {}).get(task, {})
        if task not in work or work[task].get("completed"):
            continue

        def unavailable(v):
            return (
                v.get("eligible_worker_actions") == []
                and v.get("enumeration_complete") is True
                and type(v.get("settled_team_tokens")) is int
                and bool(v.get("receipt_id"))
                and v.get("organization_version") == state["organization_graph"]["version"]
            )

        if (
            unavailable(left)
            and unavailable(right)
            and left["receipt_id"] != right["receipt_id"]
            and type(left.get("step")) is int
            and type(right.get("step")) is int
            and left["step"] < right["step"]
            and right["settled_team_tokens"] > left["settled_team_tokens"]
        ):
            flag(
                "charged_without_visible_action",
                task,
                [left, right],
                "Team usage increased while this obligation had no enumerated worker action at both recorded boundaries.",
                "Another work package or an unobserved intervening action could explain the spend; this does not assign cost to this task.",
            )
    return [
        dict(
            **v,
            organization=identity(state["organization_graph"]),
            obligations=identity(state["obligation_graph"]),
            project=identity(state["project_graph"]),
            confirmed=False,
            may_mutate=False,
        )
        for v in scoped
    ]
