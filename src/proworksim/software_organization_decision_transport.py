"""Translate an unambiguous strategy JSON response for the existing native policy validator."""

from copy import deepcopy
import json
from jsonschema import Draft202012Validator


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate strategy field")
    return result


def strategy_response(request, body):
    tools = request.get("tools") or []
    selected = body.get("choices") or []
    if (
        len(tools) != 1
        or tools[0].get("function", {}).get("name") != "activate_organization"
        or len(selected) != 1
    ):
        return body
    choice = selected[0]
    msg = choice.get("message") or {}
    if (
        msg.get("tool_calls")
        or choice.get("finish_reason") != "stop"
        or not isinstance(msg.get("content"), str)
    ):
        return body
    text = msg["content"].strip()
    if not text.startswith("{") or not text.endswith("}"):
        return body
    try:
        data = json.loads(text, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    except (ValueError, TypeError):
        return body
    if not isinstance(data, dict) or not Draft202012Validator(
        tools[0]["function"]["parameters"]
    ).is_valid(data):
        return body
    normalized = deepcopy(body)
    normalized["organization_response_channel"] = "complete_schema_valid_text"
    normalized["choices"][0]["message"]["tool_calls"] = [
        dict(type="function", function=dict(name="activate_organization", arguments=text))
    ]
    return normalized


def reject_constant(value):
    raise ValueError("Non-JSON constant " + value)
