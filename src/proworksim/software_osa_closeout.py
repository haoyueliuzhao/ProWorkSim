"""Optional late-budget worker guidance from the currently authorized observation."""

from .software_context_builder_v230 import compact, identity, object_text
from .software_context_v232 import checked_context
from .software_fixed_organization_clone_v131 import clone_function
from .software_graph_execution_v230 import CALL_BOUND
from .software_organization_v232 import Endpoint, OrganizationExecution


def failed_report(messages, ref):
    """Use only the member's visible, successful run_tests receipts for this workspace."""
    calls = {}
    report = None
    inspected = False
    for msg in messages:
        if msg["role"] == "assistant":
            calls.update({c["id"]: c["function"]["name"] for c in msg.get("tool_calls") or []})
        if msg["role"] != "tool":
            continue
        tool = calls.get(msg.get("tool_call_id"))
        body = object_text(msg.get("content")) or {}
        result = body.get("result")
        if body.get("ok") is not True or not isinstance(result, dict):
            continue
        if (
            tool == "run_tests"
            and result.get("source_reference") == ref
            and result.get("executed") is True
        ):
            report = result.get("report_id") if result.get("passed") is False else None
            inspected = False
        if tool == "read_test_result" and report and result.get("report_id") == report:
            inspected = True
    return report, inspected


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
    if action == "read_test_result":
        report, inspected = failed_report(raw["messages"], ref)
        if report:
            data["delivery_gap"]["report_id"] = report
            if inspected:
                data["delivery_gap"].update(
                    next_tool=None,
                    reason="You inspected the failed report. Use its evidence to address the failure before attempting completion.",
                )
            else:
                data["delivery_gap"]["arguments"] = {"report_id": report}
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
