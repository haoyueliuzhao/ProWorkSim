"""Passive cross-graph candidates with explicit provenance, scope, and feasible response alternatives."""

from .software_organization_pattern_index import NEEDS, vector
from .software_obligation_inconsistencies import observe
from .software_organization_experience import identity


def candidates(state, activity=None, previous_activity=None):
    g = state["project_graph"]
    o = state["organization_graph"]
    work = o["work"]
    rows = []

    def add(kind, category, scope, axes, evidence, claim, uncertainty):
        ops = []
        for key, c in state["candidates"].items():
            mapped = vector(c["operations"])
            if any(mapped[d]["changed"] for d in axes):
                ops.append(key)
        rows.append(
            dict(
                kind=kind,
                category=category,
                project_node=identity(g),
                organization_node=identity(o),
                obligation_node=identity(state["obligation_graph"]),
                affected=scope,
                dimensions=list(axes),
                event_ref=evidence,
                impact=claim,
                alternative=uncertainty,
                dimension_compatible_menu=sorted(ops),
                legality_at_capture=bool(ops),
                organization_need="requires_independent_assessment",
                activated=False,
            )
        )

    for item in observe(state, activity=activity, previous_activity=previous_activity):
        k = item["kind"]
        _, axes = NEEDS.get(k, (None, ()))
        cls = (
            "project"
            if k
            in (
                "repeat",
                "regression",
                "regression_signal",
                "contradictory_verification",
                "conflict",
            )
            else "organization"
            if k in ("orphaned", "duplicate_ownership", "charged_without_visible_action")
            else "project_organization"
        )
        add(k, cls, item["scope"], axes, item["source_id"], item["fact"], item["alternative"])
    cv = g.get("candidate_validation") or {}
    patch = cv.get("patch_id")
    source = cv.get("source_reference")
    grants = state.get("execution_access") or {}
    if patch and source and cv.get("target_member"):
        for k, w in work.items():
            reviewer = w.get("reviewer")
            owner = w.get("owner")
            if (
                cv["target_member"] != owner
                or not reviewer
                or reviewer == owner
                or w.get("completed")
            ):
                continue
            a = grants.get(reviewer, {})
            if "review_patches" not in a or "workspace_tree" not in a or not cv.get("tree_hash"):
                continue
            if patch not in a["review_patches"] and a["workspace_tree"] != cv["tree_hash"]:
                add(
                    "unacquired_review_target",
                    "project_organization",
                    k,
                    ("D3", "D5", "D6"),
                    identity(
                        [k, reviewer, source, patch, a["review_patches"], a["workspace_tree"]]
                    ),
                    "Assigned reviewer has neither the target tree nor a listed grant to review the published patch.",
                    "Owner may be preparing a legitimate transfer; confirm expected validation and secure acquisition.",
                )
    return rows
