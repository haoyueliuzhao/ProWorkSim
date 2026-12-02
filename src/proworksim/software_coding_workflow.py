"""Current OSA-managed coding interface for new tasks and restored sessions."""

from copy import deepcopy
import json

from jsonschema import Draft202012Validator

from . import software_workflow_context_v261 as display
from . import software_workflow_policy_v261 as policy
from .software_context_builder_v230 import compact, identity, object_text
from .software_fixed_organization_clone_v131 import clone_function
from .software_membership_v247 import INSTRUCTION as MEMBER_PREFIX
from .software_workflow_v261 import World as EpisodeWorld, install as original_install

OLD = display.OLD
public_state, snapshot = policy.public_state, policy.snapshot


def current_role_text(text, actor, current):
    """Remove up to the two known generated prefixes. The issue can start on the very next line."""
    rest = text
    for _ in range(2):
        if rest.startswith(MEMBER_PREFIX):
            rest = rest[len(MEMBER_PREFIX) :].removeprefix(" Your identity is " + actor + ".")
        elif rest.startswith(OLD):
            line, nl, tail = rest.partition("\n")
            if not nl or not line.rstrip("\r").endswith(
                (
                    "Use the actual declared tools and original public task.",
                    "These tools do not transfer responsibility, accept a review, or submit.",
                )
            ):
                break
            rest = tail
        else:
            break
        rest = rest.lstrip("\r\n")
    return text if rest == text else current + "\n\n" + rest


def current_order(text):
    """Expose the actual Worker API for the package-readiness operation in trusted OSA messages."""
    if text.startswith("Verification work order "):
        lead, sep, body = text.partition("\n")
        data = object_text(body)
        if sep and isinstance(data, dict) and data.get("first_tool") == "work_readiness":
            data = {**data, "first_tool": "dynamic_status", "status_view": "package"}
            return lead + sep + compact(data)
    if text.startswith("Current public organization decision: "):
        lead, _, body = text.partition(": ")
        data = object_text(body)
        first = ((data or {}).get("execution_plan") or {}).get("immediate_action") or {}
        action = first.get("action")
        if isinstance(action, str) and action.startswith("work_readiness"):
            first["action"] = (
                "dynamic_status(view=package, task_id=<assigned package>)"
                + action[len("work_readiness") :]
            )
            return lead + ": " + compact(data)
    return text


def project(raw, actor, role, version, history, peers, full):
    if role not in {"worker", "condenser"}:
        return display.project(raw, actor, role, version, history, peers, full)
    # The audited v261 presentation remains reproducible. Normalize only harness-owned instructions here.
    wire = {**raw, "messages": [dict(m) for m in raw["messages"]]}
    current = display.CURRENT + (display.FULL if full else display.BASIC)
    for msg in wire["messages"]:
        text = msg.get("content")
        if msg["role"] != "user" or not isinstance(text, str):
            continue
        order = current_order(text)
        if order != text:
            msg["content"] = order
            continue
        prefix = "Work observation: " if text.startswith("Work observation: ") else ""
        data = object_text(text[len(prefix) :])
        if (
            isinstance(data, dict)
            and isinstance(data.get("observation"), dict)
            and isinstance(data.get("role_task"), str)
        ):
            role_task = current_role_text(data["role_task"], actor, current)
            if role_task != data["role_task"]:
                msg["content"] = prefix + compact({**data, "role_task": role_task})
    shown, meta = display.project(wire, actor, role, version, history, peers, full)
    meta["original_wire"] = identity(raw)
    for item, original in zip(meta["items"], raw["messages"]):
        item["source_hash"] = identity(original)
    return shown, meta


class Execution(display.Execution):
    __init__ = clone_function(display.Execution.__init__, {**vars(display), "project": project})


def wire(state):
    req = policy.wire(state)
    spec = req["tools"][0]["function"]["parameters"]["properties"]
    choices = spec["work_plan"]["properties"]["first_tool"]["enum"]
    if "work_readiness" in choices:
        choices[choices.index("work_readiness")] = "dynamic_status"
    public = json.loads(req["messages"][1]["content"])
    for row in public["candidates"]:
        if row.get("first_tool") == "work_readiness":
            row["first_tool"] = "dynamic_status"
            dep = next((op for op in row["operations"] if op["operation"] == "DEPEND"), None)
            if dep:
                row["worker_arguments"] = {"view": "package", "task_id": dep["task"]}
        if row.get("next_action") == "work_readiness":
            row["next_action"] = "dynamic_status with view=package on the assigned work"
    req["messages"][1]["content"] = compact(public)
    return req


def apply(world, runtime, state, args):
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    plan = args.get("work_plan") or {}
    if plan.get("first_tool") == "dynamic_status":
        args = {**args, "work_plan": {**plan, "first_tool": "work_readiness"}}
    return policy.apply(world, runtime, state, args)


class Observer(policy.Observer):
    def track_product(self, outcome):
        action = outcome.get("decision") or {}
        args = action.get("arguments") or {}
        if (
            action.get("action") == "dynamic_status"
            and args.get("view", "package") == "package"
            and args.get("task_id")
        ):
            outcome = {**outcome, "decision": {**action, "action": "work_readiness"}}
        return super().track_product(outcome)


class World(EpisodeWorld):
    def _request_link(self, actor, tool, args):
        response = super()._request_link(actor, tool, args)
        r = self.control()["channel_requests"][response["channel_request"]["id"]]
        # An explicit new request can be reassessed after a material public change.
        basis = (
            self.control()["version"],
            [
                (t, self.epoch(t), self._task(t)["owner"], self.dynamic()["work"][t]["reviewer"])
                for t in r["tasks"]
            ],
        )
        signature = policy.ctrl.sha(basis)
        if r["status"] in {"declined", "deferred"} and r.get("request_basis") != signature:
            self._event_dynamic(
                actor,
                "channel_reassessment_requested",
                request=r["id"],
                previous_status=r["status"],
                previous_reason=r.get("reason"),
            )
            r.update(status="pending")
        r["request_basis"] = signature
        response["channel_request"] = deepcopy(r)
        return response


def install(prepared, owner):
    w = original_install(prepared, owner, full=True)
    w.__class__ = World
    return w
