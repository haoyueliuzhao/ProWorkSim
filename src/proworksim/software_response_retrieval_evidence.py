"""Development selector that can retain simultaneous source-bound conditions in a single native state."""

from .software_organization_experience_context import retrieve_response, response_context
from .software_conditional_experience import context
from .software_experience_applicability import signals


def response_choices(records, state):
    baseline = retrieve_response(records, state)
    observed = {
        (axis, value)
        for axis, values in context("response", response_context(state)[0]).items()
        for value in values
    }
    prev = [v["id"] for v in baseline["cards"]]
    candidates = state.get("candidates", {})
    evidence = signals(state)
    g = state["project_graph"]
    cv = g.get("candidate_validation") or {}
    patch = cv.get("patch_id")
    ref = cv.get("source_reference")
    rank = []
    reasons = {}
    for rid, record in records.items():
        if record["kind"] != "ResponseExperience" or not record.get("active"):
            continue
        if any((v["axis"], v["fact"]) not in observed for v in record["required"]) or any(
            (v["axis"], v["fact"]) in observed for v in record["excluded"]
        ):
            reasons[rid] = dict(
                eligible=False,
                reason="Required present conditions missing or a known exclusion applies.",
            )
            continue
        ops = set(record["intervention"]["operations"]) - {"KEEP"}
        legal = [
            k for k, v in candidates.items() if ops == {z["operation"] for z in v["operations"]}
        ]
        if not legal and ops:
            legal = [
                k for k, v in candidates.items() if ops <= {z["operation"] for z in v["operations"]}
            ]
        if ops and not legal:
            reasons[rid] = dict(
                eligible=False,
                reason="No archived alternative implements all historical operations.",
            )
            continue
        bound = []
        if ops == {"LINK", "TURN"}:
            bound = [s for s in evidence if s["kind"] == "handoff"]
        elif "VERIFY" in ops and patch and ref and not cv.get("exact_peer_test_sequences"):
            # Only consider a specific published candidate and a valid route to obtain it.
            routes = [
                q
                for q in g.get("channel_requests", [])
                if q.get("tool") == "handoff_patch"
                and q.get("patch_id") == patch
                and q.get("status") == "pending"
            ]
            access = state.get("execution_access") or {}
            already_accessible = any(
                patch in access.get(candidates[k].get("producer"), {}).get("review_patches", [])
                for k in legal
            )
            if routes or already_accessible:
                bound = [
                    s for s in evidence if s["kind"] in {"verification", "regression", "handoff"}
                ]
        elif "ROLE" in ops:
            bound = [s for s in evidence if s["kind"] in {"repeat", "regression", "conflict"}]
        if rid not in prev and not bound:
            reasons[rid] = dict(
                eligible=False,
                reason="Neither prior conditional match nor a scoped new evidence route.",
            )
            continue
        # Two independent evidence anchors outrank a generic workload label; preserve former order on ties.
        index = prev.index(rid) if rid in prev else len(prev)
        score = (int(bool(bound)), len({v["source_id"] for v in bound}), -index)
        rank.append((score, rid))
        reasons[rid] = dict(
            eligible=True,
            candidates=legal,
            support=[v["source_id"] for v in bound],
            baseline=rid in prev,
            rank=score,
        )
    ranked = sorted(rank, key=lambda v: (tuple(-a for a in v[0]), v[1]))
    return dict(selected=[k for _, k in ranked[:2]], assessments=reasons, intervention="UNASSESSED")
