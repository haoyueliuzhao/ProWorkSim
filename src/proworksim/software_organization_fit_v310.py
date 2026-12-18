"""Candidate-stage ablation for v310. No use of scoring data or future events.

Apply to the v309 feasible set. A blocked option does not block the task,
ordinary worker checks, independent test design, KEEP, or final delivery.
"""

from .software_adaptive_team_v309 import legal_menu as baseline_menu
from . import software_product_flow as flow


def access_route(state, op):
    """Resolve the *assigned package's* source before checking a reviewer's grant."""
    task = op["task"]
    target = state["project_graph"]["structural_facts"]["owner_versions"].get(task)
    if not target:
        return "unbound"
    owner = state["organization_graph"]["work"][task]["owner"]
    data = state["execution_access"]
    member = data.get(op["member"], {})
    ref = target["object_id"] + "/" + target["version_id"]
    source = data.get(owner, {})
    if source.get("workspace") != ref:
        return "unbound"
    if (
        "run_tests" in member.get("native_tools", ())
        and source.get("workspace_tree")
        and member.get("workspace_tree") == source["workspace_tree"]
    ):
        return "same_tree"
    for pid in member.get("review_patches", []):
        grants = member.get("review_grants_by_patch", {}).get(pid, ())
        if member.get("published_versions", {}).get(pid) == ref and task in grants:
            return "granted_patch"
    return "unavailable"


def shadow_guard(state, ops):
    """Offline menu ablation, based only on pre-decision public state."""
    graph = state["organization_graph"]
    if any("consumes" in job for job in graph["work"].values()) and flow.would_block_own_input(
        graph["work"], ops
    ):
        return flow.BLOCKED
    active = state["project_graph"]["structural_facts"]["active_work"]
    for o in ops:
        if o["operation"] == "VERIFY" and access_route(state, o) in ("unavailable", "unbound"):
            return "no bound package version accessible for verdict"
        if o["operation"] != "DEPEND":
            continue
        task = o["task"]
        if o["upstream"] in graph["work"][task]["dependencies"]:
            return "existing prerequisite: show coordination or priority separately"
        if task in active.values():
            return "downstream is active: adding this prerequisite has no symmetric release"
    return None


def guarded_menu(state):
    """Return the revised choices and named exclusions, before any model decision."""
    packet, products, removed = baseline_menu(state)
    excluded = {}
    for key, candidate in list(packet["choices"].items()):
        reason = shadow_guard(state, candidate["operations"])
        if reason:
            excluded[key] = reason
            del packet["choices"][key]
            del products[key]
    if set(products) != set(packet["choices"]):
        raise ValueError("Product and choice IDs differ")
    return packet, products, removed, excluded
