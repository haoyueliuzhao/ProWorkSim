"""Constrain the submission schema during decoding; never edit model output."""

from copy import deepcopy
import local_tools_v319 as prior


def prepare(payload):
    # The tools array may still be shared with the SDK's signed request.
    if not payload.get("tools"):
        return payload
    result = dict(payload, tools=deepcopy(payload["tools"]))
    for tool in result["tools"]:
        fn = tool["function"]
        if fn["name"] != "submit_integration":
            continue
        schema = fn.get("parameters", {})
        if not (
            schema.get("type") == "object"
            and schema.get("properties") == {}
            and schema.get("additionalProperties") is False
            and schema.get("required", []) == []
        ):
            raise ValueError("Submission signature changed; requalify before decoding")
        fn["strict"] = True
    return result


def install(local, replica, *, max_replicas=2):
    if max_replicas not in (2, 4) or replica not in range(max_replicas):
        raise ValueError("Unknown model replica")
    prior.install(local)
    if local.VERSION != "local-v319":
        raise RuntimeError("Requires fresh process")
    translate = local.translate
    local.translate = lambda key, wire: prepare(translate(key, wire))
    local.VERSION = "local-v320"
    local.WORK = local.WEIGHTS / "v320"
    local.REPLICA = replica


def require_complete_submission(choice):
    """Never allow a parser's empty object from a truncated response to sign."""
    for call in choice["message"].get("tool_calls") or []:
        if (
            call.get("function", {}).get("name") == "submit_integration"
            and choice.get("finish_reason") != "tool_calls"
        ):
            raise ValueError("Incomplete local submission cannot authorize delivery")
