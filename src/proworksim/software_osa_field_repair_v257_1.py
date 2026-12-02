"""One bounded proposal repair against an immutable draft. No Worker or graph mutation."""

from copy import deepcopy
import json

from jsonschema import Draft202012Validator, ValidationError
from . import software_osa_refinement_v257 as prior


def edit_menu(draft, schema):
    """Expose existing schema leaves, missing fields, and removal of undeclared keys."""
    sets, drops = {}, {}

    def walk(obj, spec, parent):
        props = spec["properties"]
        for key, value in props.items():
            path = parent + (key,)
            if key in obj and isinstance(obj[key], dict) and "properties" in value:
                walk(obj[key], value, path)
            else:
                sets[json_pointer(path)] = path
            if key in obj and key not in spec.get("required", []):
                drops[json_pointer(path)] = path
        for key in obj.keys() - props.keys():
            path = parent + (key,)
            drops[json_pointer(path)] = path

    walk(draft, schema, ())
    # Do not reselect an already legal organizational package in a work-order repair.
    if draft.get("choice") in schema["properties"]["choice"]["enum"]:
        sets.pop("/choice", None)
    return sets, drops


def json_pointer(path):
    return "".join("/" + key.replace("~", "~0").replace("/", "~1") for key in path)


def patch_wire(wire, draft, finding):
    req = deepcopy(wire)
    sets, drops = edit_menu(draft, wire["tools"][0]["function"]["parameters"])
    spec = prior.current.paired.original.obj(
        set_fields={
            "type": "array",
            "items": prior.current.paired.original.obj(
                field={"type": "string", "enum": list(sets)}, value={}
            ),
        },
        remove_fields={
            "type": "array",
            "uniqueItems": True,
            "items": {"type": "string", "enum": list(drops)} if drops else False,
        },
    )
    req["tools"] = [
        dict(
            type="function",
            function=dict(
                name="repair_fields",
                description="Return atomic edits to an existing proposal.",
                parameters=spec,
            ),
        )
    ]
    req["messages"][0]["content"] += (
        "\nYou are now repairing the draft. Issue one repair_fields call only. Preserve the legal organization choice."
    )
    req["messages"].append(
        dict(
            role="user",
            content=json.dumps(
                {
                    "instruction": "Address the given findings in one patch. Set only relevant fields, using the original field types. Remove extraneous fields when needed. Leave other fields unchanged. Supply both arrays. Do not activate the proposal.",
                    "draft": draft,
                    "finding": finding,
                    "proposal_schema": wire["tools"][0]["function"]["parameters"],
                },
                ensure_ascii=False,
            ),
        )
    )
    return req


def apply_edits(draft, wire, patch, spec):
    Draft202012Validator(spec).validate(patch)
    sets, drops = edit_menu(draft, wire["tools"][0]["function"]["parameters"])
    edits = [(sets[e["field"]], False, e["value"]) for e in patch["set_fields"]]
    edits += [(drops[key], True, None) for key in patch["remove_fields"]]
    paths = [path for path, _, _ in edits]
    if len(set(paths)) != len(paths) or any(
        path[:i] in paths for path in paths for i in range(1, len(path))
    ):
        raise ValueError("Duplicate or overlapping field edits")
    candidate = deepcopy(draft)
    for path, delete, value in edits:
        parent = candidate
        for key in path[:-1]:
            parent = parent[key]
        if delete:
            del parent[path[-1]]
        else:
            parent[path[-1]] = deepcopy(value)
    if candidate == draft:
        raise ValueError("Repair made no change")
    return candidate


def as_tool(obj):
    return {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "activate_organization",
                                "arguments": json.dumps(obj, ensure_ascii=False),
                            }
                        }
                    ]
                }
            }
        ]
    }


def decide_route(trial, arm):
    draft = trial["draft"]
    findings = list(trial["draft_rule_findings"])
    if arm != "R":
        review = trial["review"]
        if review and review["decision"] == "ABSTAIN":
            return "hold", "Reviewer abstained"
        if not review and not findings:
            return "hold", "No usable review"
        if review and review["decision"] == "REVISE":
            findings.append(review["finding"])
    return ("repair", "\n".join(findings)) if findings else ("keep", "")


def repair(trial, arm, state, wire, call):
    draft = trial["draft"]
    route, finding = decide_route(trial, arm)
    result = dict(route=route, finding=finding, final=None, released=False, mode=None)
    if route == "hold":
        return result
    if route == "keep":
        result.update(final=draft, released=draft["compiled"])
        return result
    original = draft["answer"]
    if arm == "L" and original is not None:
        mode = "fields"
        request = patch_wire(wire, original, finding)
        patch, _, error = prior.read_tool(call(request, mode), "repair_fields")
        result.update(mode=mode, patch=patch)
        if error:
            return {**result, "error": error}
        try:
            obj = apply_edits(original, wire, patch, request["tools"][0]["function"]["parameters"])
        except (ValueError, KeyError, TypeError) as exc:
            return {**result, "error": str(exc)[:500]}
        except ValidationError as exc:
            return {**result, "error": exc.message[:500]}
        body = as_tool(obj)
    else:
        mode = "whole"
        request = prior.revise_wire(wire, draft["raw"], finding)
        request["messages"][0]["content"] += (
            "\nKeep the draft's organization choice if it is in the offered enum. Address the supplied defects."
        )
        body = call(request, mode)
    final = prior.inspect_plan(state, "B", body)
    errors = prior.rule_findings(state, final)
    obj = final["answer"]
    if (
        original
        and original.get("choice")
        in wire["tools"][0]["function"]["parameters"]["properties"]["choice"]["enum"]
        and obj
        and obj.get("choice") != original["choice"]
    ):
        errors.append("Changed a previously legal organization choice")
    if obj is not None and obj == original:
        errors.append("Repair made no change")
    return {**result, "mode": mode, "final": final, "released": not errors, "errors": errors}
