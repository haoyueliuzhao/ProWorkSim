"""Surface the world's validated closing action after the current version passes tests."""

from .software_context_builder_v230 import compact, identity, object_text
from .software_fixed_organization_clone_v131 import clone_function
from .software_graph_execution_v230 import CALL_BOUND
from .software_organization_v232 import Endpoint, OrganizationExecution
from .software_osa_closeout import closeout_context


def ready_context(raw, actor, role, version, history=()):
    shown, manifest = closeout_context(raw, actor, role, version, history)
    if role != "worker" or not manifest["snapshots"]:
        return shown, manifest
    i = manifest["snapshots"][-1]["index"]
    obs = object_text(raw["messages"][i]["content"])["observation"]
    status = obs.get("delivery_status", {})
    ready = obs.get("delivery_readiness", {})
    ref = obs.get("workspace_reference")
    budget = obs.get("team_model_budget", {}).get("available_tokens")
    tests = obs.get("current_version_test_coverage", {}).get("public_repository_tests", {})
    patch = status.get("current_effective_patch_id")
    if (
        not ref
        or ref != status.get("source_reference")
        or ref != (ready.get("final_identity") or {}).get("source_reference")
        or actor != status.get("designated_delivery_member")
        or status.get("legal_delivery_id")
        or type(budget) is not int
        or budget > 6 * CALL_BOUND
        or tests.get("executed") is not True
        or tests.get("passed") is not True
        or not status.get("current_workspace_has_net_changes")
    ):
        return shown, manifest
    actions = [a for a in ready.get("next_actions", []) if a.get("actor") == actor]
    if not patch:
        args = status.get("fix_patch_arguments")
        if not isinstance(args, dict) or "task_ids" not in args:
            return shown, manifest
        action = {"tool": "fix_patch", "arguments": args}
    elif patch not in ready.get("current_fixed_patch_ids", []):
        return shown, manifest
    elif (
        ready.get("ready_to_submit") is True
        and not ready.get("gaps")
        and any(a.get("tool") == "submit_integration" for a in actions)
    ):
        action = {"tool": "submit_integration", "arguments": {}}
    else:
        candidates = [
            a
            for a in actions
            if a.get("tool") == "complete_work" and a.get("arguments", {}).get("patch_id") == patch
        ]
        if len(candidates) != 1:
            return shown, manifest
        action = {k: candidates[0][k] for k in ("tool", "arguments")}
    if action["tool"] not in {t["function"]["name"] for t in shown["tools"]}:
        return shown, manifest
    msg = object_text(shown["messages"][i]["content"])
    msg["delivery_gap"] = dict(
        source_reference=ref,
        patch_id=patch,
        available_team_tokens=budget,
        next_tool=action["tool"],
        arguments=action["arguments"],
        reason="The current version has passed its public check. Perform the indicated explicit closing action for this version.",
    )
    shown["messages"][i]["content"] = compact(msg)
    manifest["items"][i]["shown_hash"] = identity(shown["messages"][i])
    manifest["shown_wire"] = identity(shown)
    return shown, manifest


class DeliveryReadyExecution(OrganizationExecution):
    def __init__(self, backend, *args, **kwargs):
        super().__init__(backend, *args, **kwargs)
        fn = clone_function(
            Endpoint.post, {**Endpoint.post.__globals__, "checked_context": ready_context}
        )
        self.worker.post = fn.__get__(self.worker)
