"""Bind choice, target and delivery identities as one legal selection before requesting a plan."""

from copy import deepcopy
from jsonschema import Draft202012Validator
from . import software_osa_verification_v255_1 as previous

original = previous.original
Observer = previous.Observer
public_state = previous.public_state
snapshot = previous.snapshot
old = previous.old


def options(state):
    graph = state["organization_graph"]
    rows = {}
    for target, t in original.targets(state).items():
        tid = t["package"]
        requirement = t["requirement"]
        owner = t["owner"]
        work = graph["work"][tid]
        existing = {owner, work.get("reviewer")}
        existing.update(m for package, m, _ in graph["roles"].values() if package == tid)
        for package, m, peer in graph["collaboration"]:
            if package == tid and owner in (m, peer):
                existing.update((m, peer))
        scoped = sorted(m for m in existing if graph["members"].get(m) == "live")
        for choice in ("KEEP", "ABSTAIN"):
            for recipient in scoped:
                rows[f"{choice}/{tid}/{requirement}/to/{recipient}"] = (choice, target, recipient)
        for cid, c in state["candidates"].items():
            packages = {op["task"] for op in c["operations"] if "task" in op}
            if packages and tid not in packages:
                continue
            rows[f"{cid}/{tid}/{requirement}"] = (cid, target, c["consumer"])
    return rows


def wire(state):
    req = previous.wire(state)
    schema = req["tools"][0]["function"]["parameters"]
    schema["properties"]["choice"]["enum"] = list(options(state))
    plan = schema["properties"]["work_plan"]
    for field in ("target", "recipient"):
        del plan["properties"][field]
        plan["required"].remove(field)
    # Set the binding instruction once: older revisions ask the model to refill these fields.
    prompt = req["messages"][0]["content"]
    start = prompt.index("4. Send exactly one activate_organization call.")
    req["messages"][0]["content"] = prompt[:start] + (
        "4. Select exactly one offered choice token and issue exactly one activate_organization call. "
        "Its components identify KEEP, ABSTAIN or a candidate, the work package and the public requirement. "
        "The executor binds the visible version, first actor and authorized recipient. KEEP and ABSTAIN "
        "also select a recipient from the listed variants. Always fill work_plan using exactly its fields. "
        "Describe the literal public input, expected output or required exception, competing behavior and "
        "concrete next action for each outcome. Worker execution, source-version binding and semantic "
        "coverage are separate facts. Do not report that a planned test has already run."
    )
    return req


def unpack(state, args):
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    choice, target, recipient = options(state)[args["choice"]]
    obj = deepcopy(args)
    obj["choice"] = choice
    obj["work_plan"].update(target=target, recipient=recipient)
    return obj


def intent(state, args):
    return previous.intent(state, unpack(state, args))


def apply(world, runtime, state, args):
    return previous.apply(world, runtime, state, unpack(state, args))
