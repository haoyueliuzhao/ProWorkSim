"""One source-bound work order for ordinary and structural OSA decisions."""

import json
from types import SimpleNamespace

from . import software_osa_structural_v260 as structural
from .software_fixed_organization_clone_v131 import clone_function

prior = structural.prior
Observer, public_state, snapshot = structural.Observer, structural.public_state, structural.snapshot
old = prior.old


def options(state):
    ordinary = structural.ordinary_state(state)
    choices = prior.preflight.prior.options(ordinary)
    obligations = prior.paired.original.targets(state)
    for cid, c in state["candidates"].items():
        if not c.get("family"):
            continue
        ops = c["operations"]
        if c["family"] == "delegate_with_prerequisite":
            scoped = {x["task"] for x in ops if x["operation"] == "DEPEND"}
        else:
            scoped = {x["task"] for x in ops if "task" in x}
        if c["family"] == "integrate_addressed_patch":
            scoped |= {
                t
                for t, w in state["organization_graph"]["work"].items()
                if w["owner"] == c["producer"] and scoped.intersection(w["dependencies"])
            }
        for target, row in obligations.items():
            if row["package"] in scoped:
                token = f"{cid}/{row['package']}/{row['requirement']}"
                choices[token] = (cid, target, c["consumer"])
    return choices


def first_tool(candidate):
    return {
        "prepare_handover": "fix_patch",
        "transfer_adopted_work": "begin_work",
        "delegate_with_prerequisite": "work_readiness",
        "integrate_addressed_patch": "integrate_patch",
    }[candidate["family"]]


def wire(state):
    base = structural.ordinary_state(state)
    req = prior.wire(base)
    props = req["tools"][0]["function"]["parameters"]["properties"]
    bound = options(state)
    props["choice"]["enum"] = list(bound)
    tools = props["work_plan"]["properties"]["first_tool"]["enum"]
    by_candidate = {}
    for token, (cid, target, recipient) in bound.items():
        by_candidate.setdefault(cid, []).append(token)
        c = state["candidates"].get(cid, {})
        if c.get("family") and first_tool(c) not in tools:
            tools.append(first_tool(c))
    # Present the token the executor actually accepts beside every alternative.
    public = dict(state)
    public["candidates"] = [
        {
            **c,
            "select_one_of": by_candidate[cid],
            **({"first_tool": first_tool(c)} if c.get("family") else {}),
        }
        for cid, c in state["candidates"].items()
        if cid in by_candidate
    ]
    public["incumbent_choices"] = {k: by_candidate.get(k, []) for k in ("KEEP", "ABSTAIN")}
    req["messages"][1]["content"] = json.dumps(public, ensure_ascii=False, separators=(",", ":"))
    req["messages"][0]["content"] += (
        "\nUse the same work_plan fields for every decision. Copy a complete choice string from "
        "select_one_of or incumbent_choices. For a structural arrangement copy its first_tool. "
        "The primary_check still measures a user-visible behavior with its own reference. Explain "
        "why the recipient needs the named product. Preparing a handoff leaves its author accountable "
        "until adoption and a subsequent transfer. Review, integration and final submission are distinct actions."
    )
    return req


prepare = clone_function(
    prior.prepare,
    {
        **vars(prior),
        "wire": wire,
        "preflight": SimpleNamespace(
            prior=SimpleNamespace(options=options),
            SCALAR=prior.preflight.SCALAR,
            render_expected=prior.preflight.render_expected,
        ),
    },
)


def selected(state, args):
    choice = args.get("choice") if isinstance(args, dict) else None
    if not isinstance(choice, str) or choice not in options(state):
        raise ValueError("Choose a complete offered package/requirement token")
    return options(state)[choice]


def compile_choice(state, args):
    cid, target, _ = selected(state, args)
    c = state["candidates"].get(cid, {})
    if not c.get("family"):
        base = structural.ordinary_state(state)
        return structural.compiler.compile_intent(base, prior.intent(base, args))
    normalized, checks = prepare(state, args)
    plan = normalized["work_plan"]
    if plan["first_tool"] != first_tool(c):
        raise ValueError("First tool disagrees with the structural operation")
    adapted = {k: args[k] for k in ("assessment", "reason", "coordination_cost", "reevaluation")}
    adapted.update(
        choice=cid,
        change_plan=dict(
            intended_use=plan["expected_artifact"],
            verification=json.dumps(checks, ensure_ascii=False),
            failure_condition=json.dumps(plan["outcome_actions"], ensure_ascii=False),
            first_action=plan["first_tool"] + " — " + plan["first_action"],
            subsequent_actions=[c["completion_evidence"], plan["reevaluate_when"]],
            preconditions=[target],
        ),
    )
    return structural.compiler.compile_intent(state, structural.selection.intent(state, adapted))


def apply(world, runtime, state, args):
    cid, _, _ = selected(state, args)
    if not state["candidates"].get(cid, {}).get("family"):
        return prior.apply(world, runtime, structural.ordinary_state(state), args)
    proposal = compile_choice(state, args)

    def execute(bound_world, operation, reason):
        previous = bound_world._operation_context
        bound_world._operation_context = {
            **previous,
            "operation_id": "osa:"
            + state["decision_key"]
            + ":"
            + structural.controller.sha(operation)[:16],
        }
        try:
            return structural.controller.execute_operation(bound_world, operation, reason)
        finally:
            bound_world._operation_context = previous

    activate = clone_function(
        structural.controller.apply,
        {
            **vars(structural.controller),
            "validate": structural.validate,
            "execute_operation": execute,
        },
    )
    return activate(world, runtime, state, proposal)
