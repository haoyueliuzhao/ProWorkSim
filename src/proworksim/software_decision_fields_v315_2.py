"""Three-field mid-task decisions. A malformed response cannot authorize any action."""

import json
import re

from . import software_organization_context_v313 as context
from .software_decision_fields_v315_1 import PROMPT, shared

FIELDS = ("choice", "gap", "review")
UPDATE = (
    PROMPT
    + """
Use the actual function call, never a text imitation. choice is KEEP, ABSTAIN or a listed ID.
gap is the organizational reason. review is a future condition for reassessment.
On correction, copy each locked value exactly and supply any missing fields."""
)
CONFIRM = """Confirm one previously selected organization decision using the offered tool once.
Return all three string fields exactly as locked. No explanation or extra fields."""
LEGACY_TAIL = re.compile(r',\s*"audit_reason"\s*:\s*\Z')


def fields(products):
    return dict(choice=["KEEP", "ABSTAIN", *products], gap=shared.GAPS, review=shared.TRIGGERS)


def request(options, packet, correction=None):
    locks = (correction or {}).get("locked", {})
    schema = shared.obj(
        {
            name: {"type": "string", "enum": [locks[name]] if name in locks else options[name]}
            for name in FIELDS
        }
    )
    # A complete candidate needs confirmation only. A missing or illegal field
    # needs the original public context. Never send the broken prose back.
    confirm = len(locks) == len(FIELDS)
    if confirm:
        trigger = packet.get("project", {}).get("trigger", {})
        data = {"project": {"trigger": {k: trigger[k] for k in ("id", "step") if k in trigger}}}
    else:
        data = dict(packet)
    if correction:
        data["repair"] = correction
    wire = shared.request(CONFIRM if confirm else UPDATE, data, schema, "organization")
    wire["tools"][0]["function"]["description"] = (
        "Return exactly choice (plan), gap (reason category), and review (reassessment trigger)."
    )
    return wire


def _confirmation_only(raw, error):
    """Recognize the specific legacy failure. This return value is never a decision."""
    prefix = raw[: error.pos]
    match = LEGACY_TAIL.search(prefix)
    if not match or re.search(r'"(?:choice|gap|review|audit_reason)"\s*:', raw[error.pos :]):
        return {}
    try:
        obj = shared._strict_json(prefix[: match.start()] + "}")
    except (ValueError, RecursionError):
        return {}
    return obj if isinstance(obj, dict) and set(obj) == set(FIELDS) else {}


def inspect_response(response, options, locked):
    """Keep accepted replies and untrusted hints in separate return positions."""
    try:
        (answer,) = response["choices"]
        if answer.get("finish_reason") in ("length", "content_filter"):
            return None, "incomplete_response", {}
        (call,) = answer["message"].get("tool_calls") or []
        fn = call["function"]
        if fn["name"] != "organization":
            return None, "wrong_function", {}
        raw = fn["arguments"]
    except (ValueError, TypeError, KeyError, AttributeError):
        return None, "one_tool_call_required", {}
    if not isinstance(raw, str):
        return None, "arguments_must_be_json", {}
    defect = None
    try:
        obj = shared._strict_json(raw)
    except json.JSONDecodeError as exc:
        obj = _confirmation_only(raw, exc)
        defect = "remove_explanation" if obj else "malformed_json"
    except (ValueError, RecursionError):
        return None, "invalid_or_duplicate_keys", {}
    if not isinstance(obj, dict):
        return None, "object_required", {}
    known = {k: obj[k] for k in FIELDS if isinstance(obj.get(k), str) and obj[k] in options[k]}
    if any(obj.get(k) != v for k, v in locked.items()):
        return None, "locked_value_mismatch", known
    if defect is None and set(obj) - set(FIELDS):
        defect = "remove_extra_fields"
    if defect is None and len(known) != 3:
        defect = "copy_allowed_values_for_" + "_".join(k for k in FIELDS if k not in known)
    if defect:
        return None, defect, known
    return known, None, {}


def query(ask, packet, options, trace):
    correction = None
    for phase in ("organization", "organization_repair"):
        wire = request(options, packet, correction)
        # Transport and budget exceptions stay on the original accounting path.
        reply = ask(wire, phase)
        locked = correction["locked"] if correction else {}
        result, error, hints = inspect_response(reply, options, locked)
        record = dict(
            phase=phase, mode=correction["mode"] if correction else "initial", locked=locked
        )
        if result is not None:
            trace.append(dict(record, reply=result))
            return result
        trace.append(dict(record, error=error, observed_fields=hints))
        # Do not bind a newly chosen action to a stale reason/trigger.
        if "choice" in hints:
            correction = dict(
                mode="confirm" if len(hints) == 3 else "repair_fields",
                locked=hints,
                problem=error,
                instruction="Repeat the locked values. Complete missing fields from their own enums.",
            )
        else:
            correction = dict(
                mode="new_decision",
                locked={},
                problem=error,
                instruction="No reliable selection. Decide afresh using one real function call.",
            )
    return None


class Strategy(context.Strategy):
    def assess(self, state, ask):
        if not self.organize:
            raise ValueError("Frozen organization")
        packet, products, removed = context.menu(state)
        trace = []
        if products:
            result = query(ask, packet, fields(products), trace)
        else:
            result = dict(choice="KEEP", gap="uncertain", review=shared.TRIGGERS[0])
            trace.append(dict(phase="no_feasible_change", reply=result))
        trace[0].update(
            menu=dict(removed=removed, available=list(products)), decision_key=state["decision_key"]
        )
        if result is None:
            trace.append(dict(phase="invalid_decision", reason_stage="format"))
            return dict(choice="INVALID"), trace
        key = result["choice"]
        decision = shared.choice_data(state, key, result["gap"], result["review"])
        if key in products:
            decision["product"] = products[key]
        return decision, trace
