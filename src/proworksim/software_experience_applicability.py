"""Evidence at the decision boundary; no retrospective grades or inferred permissions."""

from collections import Counter
from .software_organization_experience import identity

# These are operational hypotheses, not established benefits.
RESPONSES = {
    ("KEEP",): (
        "Maintain the responsibilities",
        "The current owner has a feasible, specific next step.",
        "The next step is blocked on work or access only another member can supply.",
    ),
    ("LINK", "TURN"): (
        "Open a delivery channel and fund a turn",
        "A named producer has information or a product for a named consumer and the exchange is blocked.",
        "The material was already received or the channel alone cannot provide it.",
    ),
    ("LINK", "SCOPE_WORK", "TURN"): (
        "Separate a bounded work scope and hand it back",
        "There are distinct uncovered obligations and the receiver can integrate the resulting product.",
        "The work duplicates an existing owner or no distinct executable scope is evidenced.",
    ),
    ("LINK", "ROLE", "TURN"): (
        "Allocate complementary diagnostic work",
        "An unresolved problem has a second accessible source or independent diagnostic action.",
        "The peer would only repeat the same check or the owner already has an actionable explanation.",
    ),
    ("LINK", "TURN", "VERIFY"): (
        "Arrange independent verification of one version",
        "A specific consequential behavior or version is unverified; a peer can acquire and test it.",
        "A binding check already covers the behavior, the candidate is inaccessible, or evidence cannot return to the owner.",
    ),
}


def lifecycle(record, *, reviews=(), contradictions=(), deprecated=False):
    """Derived export label. Promotions need reviewed, independent, source-backed observations."""
    if deprecated:
        if not contradictions or not all(
            r.get("source") and r.get("reason") for r in contradictions
        ):
            raise ValueError("Deprecation needs a documented counterexample or changed condition")
        return "Deprecated"
    observed = {
        r["task"]
        for r in reviews
        if r.get("task")
        and r.get("source")
        and r.get("reviewer")
        and r.get("adopted") is True
        and r.get("verified") is True
    }
    if len(observed) >= 2:
        from .software_conditional_experience import validate

        validate(record)
        controlled = {
            r["task"]
            for r in reviews
            if r.get("task") in observed
            and r.get("frozen_comparison")
            and r.get("paired_gain") is True
        }
        if len(controlled) >= 2 and record.get("effect") in {"Effective", "Conditional"}:
            return "Validated"
        return "Supported"
    return "Hypothesis"


def catalogue(records):
    out = {}
    for rid, r in sorted(records.items()):
        if r["kind"] != "ResponseExperience":
            continue
        ops = tuple(sorted(r["intervention"]["operations"]))
        title, condition, excluded = RESPONSES[ops]
        examples = r["observations"]
        out[rid] = dict(
            title=title,
            L1=dict(
                operations=list(ops),
                historical_observations=len(examples),
                sources_digest=identity([v["source"] for v in examples]),
            ),
            L2="Check whether " + condition[0].lower() + condition[1:],
            L3=dict(action=title, applies_if=condition, exclude_if=excluded),
            prior_observed_triggers=r["situation"]["anomaly"],
            evidence_level=r["evidence"]["level"],
            lifecycle=lifecycle(r),
            causal_effect=r["effect"],
        )
    return out


def signals(state):
    """Potential inconsistencies. Every candidate needs an affected scope and a falsifier."""
    g = state["project_graph"]
    org = state["organization_graph"]
    work = org["work"]
    out = []

    def add(kind, scope, path, receipt, why, alternative):
        if scope and receipt:
            out.append(
                dict(
                    kind=kind,
                    scope=scope,
                    path=path,
                    source_id=identity(receipt),
                    fact=why,
                    alternative=alternative,
                    intervention="UNASSESSED",
                )
            )

    incident = g.get("incident") or {}
    t = g.get("trigger") or {}
    cmp = g.get("test_outcome_comparison") or {}
    if (
        incident.get("target")
        and len(set(incident.get("receipts") or [])) >= 2
        and len(incident.get("tested_versions") or []) >= 2
    ):
        add(
            "repeat",
            incident.get("package"),
            "incident",
            incident,
            "Multiple observed failures bound to a test target and revisions.",
            "A new failure may be informative or a repair may already be in progress.",
        )
    if (
        cmp.get("public_pytest_node")
        and cmp.get("earlier", {}).get("node_outcome") in {"failed", "passed"}
        and cmp.get("later", {}).get("node_outcome") == "failed"
        and all(
            cmp[k].get("journal_evidence_sha256") and cmp[k].get("version")
            for k in ("earlier", "later")
        )
    ):
        add(
            "regression" if cmp["earlier"]["node_outcome"] == "passed" else "repeat",
            cmp["public_pytest_node"],
            "test_outcome_comparison",
            cmp,
            "Same named case has two journal-backed outcomes.",
            "Check environment and test changes before attributing a cause.",
        )
    elif t.get("type") == "regression" and t.get("command") and t.get("id"):
        add(
            "regression_signal",
            t.get("target") or t.get("command"),
            "trigger",
            t,
            "Native regression signal on a recorded command; case identity may be unavailable.",
            "A different case inside a suite may account for aggregate failure.",
        )
    e = g.get("work_event") or {}
    if e.get("conflicts"):
        add(
            "conflict",
            e.get("task") or e.get("patch"),
            "work_event",
            e,
            "The integration receipt records unresolved conflicts.",
            "A later clean merge can already supersede this receipt.",
        )
    for item in g.get("channel_requests") or []:
        if (
            item.get("status") == "pending"
            and item.get("tool") == "handoff_patch"
            and item.get("patch_id")
            and item.get("recipient")
        ):
            add(
                "handoff",
                item.get("tasks") or item["patch_id"],
                "channel_requests",
                item,
                "The identified patch exchange is pending for this recipient.",
                "The recipient may already hold the version by another authorized route.",
            )
    for k, w in work.items():
        if w.get("completed"):
            continue
        owner = w.get("owner")
        if owner and org["members"].get(owner) in ("retired", "exited", "inactive"):
            add(
                "orphaned",
                k,
                "organization_graph.work",
                w,
                "Open obligation remains assigned to an inactive owner.",
                "A successor may already be assigned under another obligation.",
            )
        access = state.get("execution_access", {}).get(owner, {})
        if (
            owner
            and "writable_packages" in access
            and isinstance(access["writable_packages"], list)
            and k not in access["writable_packages"]
            and not w.get("children")
        ):
            add(
                "permission",
                k,
                "execution_access",
                access,
                "Owner is absent from the explicit list of writable packages.",
                "This obligation may only require an observation.",
            )
        for dep in w.get("dependencies") or []:
            if (
                isinstance(dep, str)
                and dep in work
                and work[dep].get("completed")
                and w.get("readiness") in ("blocked", "not_ready")
            ):
                add(
                    "dependency",
                    k,
                    "organization_graph.work",
                    [w, work[dep]],
                    "Declared predecessor is complete while dependent remains blocked.",
                    "Another prerequisite may still be outstanding.",
                )
    cv = g.get("candidate_validation") or {}
    exact = cv.get("exact_final_test")
    if (
        cv.get("source_reference")
        and (t.get("type") == "verification" or cv.get("stage") == "CANDIDATE_CREATED")
        and not exact
    ):
        add(
            "verification",
            cv.get("source_reference"),
            "candidate_validation",
            cv,
            "Current candidate has no recorded exact final test.",
            "The owner may already be able to perform the check.",
        )
    if (
        isinstance(exact, dict)
        and exact.get("source_reference")
        and cv.get("source_reference")
        and exact["source_reference"] != cv["source_reference"]
    ):
        add(
            "wrong_review_version",
            cv["source_reference"],
            "candidate_validation",
            cv,
            "Recorded verification targets another version.",
            "The tested version could be explicitly content-identical.",
        )
    if (
        isinstance(exact, dict)
        and exact.get("execution_status") == "FAILED"
        and cv.get("stage") in ("VERIFIED", "TESTED_ON_FINAL_TREE")
        and cv.get("semantic_status") == "VERIFIED"
    ):
        add(
            "contradictory_verification",
            cv.get("source_reference"),
            "candidate_validation",
            cv,
            "A failed check coexists with a verified label.",
            "The evidence may concern different required behaviors.",
        )
    return out


def strata(state):
    tags = {s["kind"] for s in signals(state)}
    g = state["project_graph"]
    cv = g.get("candidate_validation") or {}
    exact = cv.get("exact_final_test") or {}
    res = set()
    if "repeat" in tags:
        res.add("repeated_failure")
    if tags & {"handoff", "dependency"}:
        res.add("dependency_handoff")
    if tags & {"regression", "regression_signal", "conflict"}:
        res.add("integration_regression")
    if tags & {"verification", "wrong_review_version", "contradictory_verification"}:
        res.add("verification_gap")
    receipt = g.get("work_event") or {}
    if not tags and (
        (
            receipt.get("command")
            and receipt.get("tool") == "complete_work"
            and not receipt.get("conflicts")
        )
        or (isinstance(exact, dict) and exact.get("execution_status") == "PASSED")
    ):
        res.add("progress_control")
    return res
