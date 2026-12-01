"""One plan field for every decision: describe the incumbent or the selected alternative."""

from copy import deepcopy
from jsonschema import Draft202012Validator
from . import software_osa_evidence_v254_1 as prior

Observer = prior.Observer
public_state = prior.public_state
snapshot = prior.snapshot
old = prior.old


def wire(state):
    req = prior.wire(state)
    schema = req["tools"][0]["function"]["parameters"]
    props = schema["properties"]
    props["work_plan"] = props.pop("change_plan")
    schema["required"].append("work_plan")
    text = req["messages"][0]["content"]
    old_rule = "For a candidate include change_plan with the concrete action, recipient use, verification and failure condition. For KEEP or ABSTAIN omit change_plan."
    if old_rule not in text:
        raise ValueError("Unrecognized conditional plan prompt")
    req["messages"][0]["content"] = text.replace(
        old_rule,
        "Always fill work_plan. For KEEP describe the incumbent's actual next check. For ABSTAIN "
        "describe the evidence needed before a decision. For a candidate describe the new worker's "
        "concrete action, recipient use, verification and failure condition. choice contains just one enum value.",
    )
    return req


def intent(state, arguments):
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(arguments)
    outgoing = deepcopy(arguments)
    plan = outgoing.pop("work_plan")
    if outgoing["choice"] in state["candidates"]:
        outgoing["change_plan"] = plan
    return prior.previous.intent(state, outgoing)


def apply(world, runtime, state, arguments):
    compiled = intent(state, arguments)
    normalized = dict(arguments)
    del normalized["work_plan"]
    if "change_plan" in compiled:
        normalized["change_plan"] = compiled["change_plan"]
    result = prior.apply(world, runtime, state, normalized)
    world.contract_observer.record(
        "PROPOSED_WORK_PLAN",
        decision_key=state["decision_key"],
        decision=result["status"],
        opportunity=runtime.opportunities,
        work_plan=arguments["work_plan"],
    )
    return result
