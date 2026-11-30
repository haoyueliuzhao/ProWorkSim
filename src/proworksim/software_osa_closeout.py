"""Optional late-budget worker guidance from the currently authorized observation."""

from .software_context_builder_v230 import compact, identity, object_text
from .software_context_v232 import checked_context
from .software_fixed_organization_clone_v131 import clone_function
from .software_graph_execution_v230 import CALL_BOUND
from .software_organization_v232 import Endpoint, OrganizationExecution


def closeout_context(raw, actor, role, version, history=()):
    shown, manifest = checked_context(raw, actor, role, version, history)
    if role != "worker" or not manifest["snapshots"]:
        return shown, manifest
    i = manifest["snapshots"][-1]["index"]
    obs = object_text(raw["messages"][i]["content"])["observation"]
    status = obs.get("delivery_status", {})
    ref = obs.get("workspace_reference")
    remaining = obs.get("team_model_budget", {}).get("available_tokens")
    if (
        type(remaining) is not int
        or remaining > 6 * CALL_BOUND
        or not ref
        or status.get("source_reference") != ref
        or not status.get("current_workspace_has_net_changes")
        or status.get("legal_delivery_id")
        or status.get("designated_delivery_member") != actor
    ):
        return shown, manifest
    coverage = obs.get("current_version_test_coverage", {}).get("public_repository_tests", {})
    if coverage.get("executed") is False:
        action = "run_tests"
        reason = "Run the applicable public check on this exact workspace. A partner's private test cannot certify this version."
    elif coverage.get("executed") and coverage.get("passed") is False:
        action = "read_test_result"
        reason = "Inspect the failed check for this version before another completion attempt. Repair applicable failures and retest edits."
    else:
        return shown, manifest
    if action not in {t["function"]["name"] for t in shown["tools"]}:
        return shown, manifest
    data = object_text(shown["messages"][i]["content"])
    data["delivery_gap"] = dict(
        source_reference=ref,
        available_team_tokens=remaining,
        next_tool=action,
        reason=reason,
        public_test_sequence=status.get("public_test_sequence"),
    )
    shown["messages"][i]["content"] = compact(data)
    manifest["items"][i]["shown_hash"] = identity(shown["messages"][i])
    manifest["shown_wire"] = identity(shown)
    return shown, manifest


class CloseoutExecution(OrganizationExecution):
    def __init__(self, backend, *args, **kwargs):
        super().__init__(backend, *args, **kwargs)
        fn = clone_function(
            Endpoint.post, {**Endpoint.post.__globals__, "checked_context": closeout_context}
        )
        self.worker.post = fn.__get__(self.worker)
