"""Worker-only execution guidance and local model serving policy."""

import json

WINDOW = 131072
OUTPUT = 32768
SUMMARY_EVENTS = 80
RULE = (
    "Choose one declared function. There is no direct script, shell or interpreter tool. "
    "For a reproducer, create a discoverable test with an assertion, then use run_tests with the public frontend. "
    "For pytest use a test_*.py file and a test_* function, then select the exact repository-relative path in targets. "
    "Zero collected cases give no evidence. Do not repeat an unchanged empty selection."
)


def prepare(payload):
    tools = payload.get("tools")
    if not tools:
        return payload
    # Native function envelopes, including staff_wait and staff_done. Arguments
    # still go through the ordinary SDK schema and authorization checks.
    payload.update(tool_choice="required", parallel_tool_calls=False)
    names = {x["function"]["name"] for x in tools}
    if "run_tests" not in names:
        return payload
    messages = payload["messages"]
    if messages[-1]["role"] != "user":
        # SDK count-only partial history has no current action card.
        return payload
    try:
        card = json.loads(messages[-1]["content"])
    except (ValueError, TypeError):
        return payload
    if not isinstance(card, dict) or not isinstance(card.get("decision_context"), dict):
        return payload
    context = card["decision_context"]
    context["tool_boundary"] = (
        "Use one declared tool. Select tests with public_tests for this repository. Zero collected cases give no evidence."
        if context.get("public_tests") else RULE
    )
    for msg in reversed(messages[-5:-1]):
        if msg.get("role") in ("tool", "assistant"):
            break
        text = msg.get("content")
        if (
            msg["role"] != "user"
            or not isinstance(text, str)
            or not text.startswith('{"public_format_feedback":')
        ):
            continue
        try:
            feedback = json.loads(text)["public_format_feedback"]
        except (ValueError, KeyError):
            continue
        if isinstance(feedback, dict) and feedback.get("status") == "decision_rejected":
            failure = (((feedback.get("parse_diagnostics") or {}).get("adapter_parser") or {}).get("failure") or {})
            field = ".".join(map(str, failure.get("field_path") or []))
            constraint = failure.get("constraint")
            detail = ""
            if field and constraint:
                detail = f" Check {field} ({constraint} {failure.get('limit', '')})."
            elif failure.get("missing_fields"):
                detail = " Required fields: " + ", ".join(failure["missing_fields"]) + "."
            context["correction"] = "Last proposal rejected. No action executed." + detail + " Use the declared arguments."
        break
    messages[-1]["content"] = json.dumps(card, ensure_ascii=False, separators=(",", ":"))
    return payload


def install(local):
    """Only invoked once in a new local episode, before loading the SDK."""
    if getattr(local, "constrained", False):
        return
    translate = local.translate
    local.constrained = True
    local.translate = lambda key, wire: prepare(translate(key, wire))
    local.WINDOW, local.OUTPUT, local.INPUT = WINDOW, OUTPUT, WINDOW - OUTPUT
    local.SUMMARY_EVENTS = SUMMARY_EVENTS
    local.WORK = local.WORK / "v319"
    local.VERSION = "local-v319"
