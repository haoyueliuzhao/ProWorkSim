"""Give each public test input its own source or independent reference procedure."""

from copy import deepcopy
import json
import re

from jsonschema import Draft202012Validator

from . import software_osa_preflight_v255_3 as preflight

original = preflight.original
public_state = preflight.public_state
Observer = preflight.Observer
snapshot = preflight.snapshot
old = preflight.old


def wire(state):
    req = preflight.prior.wire(state)
    plan = req["tools"][0]["function"]["parameters"]["properties"]["work_plan"]
    for name in ("public_input", "expected_result", "expected_artifact"):
        del plan["properties"][name]
        plan["required"].remove(name)
    text = {"type": "string", "pattern": r"\S"}
    plan["properties"]["checks"] = {
        "type": "array",
        "minItems": 1,
        "description": "One entry per distinct input. Keep whitespace significant to the example.",
        "items": original.obj(
            input=text,
            basis={"enum": ["issue", "derive"]},
            reference={
                **text,
                "description": "issue: copy the exact expected behavior or expression from the public issue. "
                "derive: give an independent way to determine the result for this exact input.",
            },
        ),
    }
    plan["required"].append("checks")
    req["messages"][0]["content"] += (
        "\nFor each check, pair one concrete input with its reference. Choose issue for a verbatim "
        "quote, including an exact scalar such as a square root if printed. Preserve its spelling. "
        "Choose derive for a control, calculation or comparison on the same input; the worker must "
        "establish the reference independently before judging the implementation. Give a different "
        "control input its own row. The controller adds the deliverable and recipient for every choice. "
        "begin_work requires ownership of an open leaf after the selected change. Patch review needs "
        "the assigned non-author reviewer and a current patch; review tests need an opened review. "
        "Use the declared fields; put rationale in reason."
    )
    return req


def quoted_reference(state, target, text):
    binding = original.targets(state)[target]
    checks = state["obligation_graph"][binding["package"]]["behavior_checks"]
    graph = state["project_graph"]
    issue = (
        graph.get("issue_source", {}).get("text") or graph.get("coverage", {}).get("issue") or ""
    )
    text = text.replace("\r\n", "\n")
    issue = issue.replace("\r\n", "\n")
    # Prefer the chosen obligation when a sibling quotes the same passage.
    ordered = sorted(checks, key=lambda check: check["requirement_id"] != binding["requirement"])
    scalar = preflight.SCALAR.fullmatch(text)
    pattern = re.compile(r"(?<![\w.+-])" + re.escape(text) + r"(?!\w|\.\d)") if scalar else None
    for check in ordered:
        quote = (check.get("public_quote") or "").replace("\r\n", "\n")
        if (
            not quote
            or quote not in issue
            or not (pattern.search(quote) if pattern else text in quote)
        ):
            continue
        source = {"requirement": check["requirement_id"], "quote": text}
        if scalar:
            try:
                source["numeric_value"] = format(preflight.value(text), ".12g")
            except ValueError:
                pass  # The quotation can describe a calculation that raises.
        return source
    raise ValueError(
        "Expected behavior is not quoted in this package; provide a derivation instead"
    )


def unpack(state, args):
    schema = wire(state)["tools"][0]["function"]["parameters"]
    Draft202012Validator(schema).validate(args)
    normalized = deepcopy(args)
    plan = normalized["work_plan"]
    choice, target, recipient = preflight.prior.options(state)[args["choice"]]
    binding = original.targets(state)[target]
    checks = []
    for row in plan.pop("checks"):
        check = {"input": row["input"]}
        if row["basis"] == "issue":
            check["public_source"] = quoted_reference(state, target, row["reference"])
            check["before_comparison"] = (
                "Confirm that the quotation gives the desired result for this exact input."
            )
        else:
            method = row["reference"].strip()
            if method == row["input"].strip() or preflight.SCALAR.fullmatch(method):
                raise ValueError("Specify how to determine the result independently for this input")
            check["independent_method"] = preflight.render_expected(method, state, target)
            check["before_comparison"] = (
                "Derive and record the reference for this input independently of the candidate."
            )
        checks.append(check)

    # The ordinary Worker work order carries the complete ordered pairs. The
    # compiled organizational intent also carries them via its verification field.
    plan["public_input"] = "Use each literal input with the reference on its own row."
    plan["expected_result"] = (
        "Planned checks. Establish each reference before using a pass or mismatch as evidence. "
        "If it cannot be established, record the result as unknown.\n"
        + json.dumps(checks, ensure_ascii=False)
    )
    product = state["candidates"].get(choice, {}).get("artifact")
    version = binding["version"]
    plan["expected_artifact"] = (
        (f"{product}. " if product else "")
        + f"Verification report for {recipient} on {binding['package']}/{binding['requirement']} "
        + f"at {version['object_id']}/{version['version_id']}. For each input record the checked "
        + "reference, actual observation or non-execution, and receipt when available."
    )
    return normalized


def intent(state, args):
    return preflight.intent(state, unpack(state, args))


def apply(world, runtime, state, args):
    return preflight.apply(world, runtime, state, unpack(state, args))
