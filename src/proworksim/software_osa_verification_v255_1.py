"""Bind the first actor from frozen authority; allow existing scoped recipients on KEEP/ABSTAIN."""

from copy import deepcopy
from jsonschema import Draft202012Validator
from . import software_osa_verification_v255 as original

public_state = original.public_state
snapshot = original.snapshot
old = original.old


class Observer(original.Observer):
    """Expose the actual result of a dispatched plan in the next public decision."""

    def __init__(self, *args):
        super().__init__(*args)
        self.plan_receipts = {}
        self.seen_commands = set()
        self.reevaluation = None

    def context(self):
        info = super().context()
        info["plan_receipts"] = dict(self.plan_receipts)
        return info

    def observe(self, outcome, facts):
        self.reevaluation = None
        result = super().observe(outcome, facts)
        if self.reevaluation and not self.w.protocol()["terminal"]:
            return {
                **facts,
                **(result or {}),
                "plan_feedback": self.reevaluation,
                "coverage": self.envelope("dispatched verification opportunity returned"),
            }
        return result

    def track_product(self, event):
        actor = event.get("worker_id")
        command = (event.get("response") or {}).get("command_id")
        if command:
            key = (actor, command)
            if key in self.seen_commands:
                return
            self.seen_commands.add(key)
        scheduled = self.pending_plans.get(actor)
        super().track_product(event)
        if not scheduled:
            return
        reply = event.get("response") or {}
        r = reply.get("result") or {}
        op = (event.get("decision") or {}).get("action")
        source = r.get("source_reference")
        target = scheduled["target"].partition("@")[2]
        exact = bool(
            source and target == str(source.get("object_id")) + "/" + str(source.get("version_id"))
        )
        if op != scheduled["tool"]:
            status = "first_action_deviated"
        elif not reply.get("ok"):
            status = "action_rejected_or_unavailable"
        elif op not in {"run_tests", "run_patch_review_tests"}:
            status = "evidence_action_performed"
        elif not r.get("executed") or not r.get("command_executed", True):
            status = "test_not_executed"
        elif not exact:
            status = "different_test_version"
        elif r.get("passed") is False:
            status = "test_failed"
        elif r.get("passed") is True:
            status = "test_passed"
        else:
            status = "unknown"
        entry = dict(
            plan_id=scheduled["plan_id"],
            target=scheduled["target"],
            actor=actor,
            action=op,
            status=status,
            source=source,
            report=r.get("report_id"),
            semantic_coverage="unknown",
        )
        self.plan_receipts[entry["plan_id"]] = entry
        if status in {"test_failed", "different_test_version", "test_not_executed"}:
            self.reevaluation = entry


def wire(state):
    request = original.wire(state)
    schema = request["tools"][0]["function"]["parameters"]["properties"]["work_plan"]
    del schema["properties"]["first_actor"]
    schema["required"].remove("first_actor")
    schema["properties"]["recipient"] = {
        "type": "string",
        "enum": list(state["organization_graph"]["members"]),
    }
    request["messages"][0]["content"] += (
        "\nThe controller fills first_actor from the selected candidate or incumbent. "
        "Set recipient to an exact member ID. For KEEP or ABSTAIN the owner may send the result to "
        "an existing scoped reviewer, collaborator or duty holder without changing the graph."
    )
    return request


def bind(state, args):
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    plan = args["work_plan"]
    target = original.targets(state)[plan["target"]]
    candidate = state["candidates"].get(args["choice"])
    graph = state["organization_graph"]
    if candidate:
        actor = candidate["producer"]
        allowed = {candidate["consumer"]}
    else:
        actor = target["owner"]
        tid = target["package"]
        work = graph["work"][tid]
        allowed = {actor, work["reviewer"]}
        allowed.update(m for t, m, _ in graph["roles"].values() if t == tid)
        for t, m, other in graph["collaboration"]:
            if t == tid and actor in {m, other}:
                allowed.update((m, other))
        allowed = {m for m in allowed if graph["members"].get(m) == "live"}
    if plan["recipient"] not in allowed:
        raise ValueError("Recipient outside the assigned package")
    normalized = deepcopy(args)
    normalized["work_plan"]["first_actor"] = actor
    compiled = original.compile_assignment(state, normalized, actor, plan["recipient"])
    return normalized, compiled


def intent(state, args):
    return bind(state, args)[1]


def apply(world, rt, state, args):
    normalized, compiled = bind(state, args)
    return original.dispatch(world, rt, state, normalized, compiled)
