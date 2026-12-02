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
from .storage import atomic_write, json_bytes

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
            if role_task == data["role_task"] and role_task.startswith((OLD, MEMBER_PREFIX)):
                # An unrecognized preamble may be issue text. Keep it verbatim under current guidance.
                role_task = current + "\n\n" + role_task
            if role_task != data["role_task"]:
                msg["content"] = prefix + compact({**data, "role_task": role_task})
    shown, meta = display.project(wire, actor, role, version, history, peers, full)
    meta["original_wire"] = identity(raw)
    for item, original in zip(meta["items"], raw["messages"]):
        item["source_hash"] = identity(original)
    return shown, meta


READ_ONLY_INSPECTIONS = frozenset(
    {
        "dynamic_status",
        "list_files",
        "read_file",
        "search_repository",
        "locate_work",
        "read_test_result",
        "read_work_event",
        "public_check_status",
    }
)


def one_inspection(body, definitions):
    """Keep the model's first read; never select among mixed writes or synthesize later reads."""
    choices = body.get("choices") or []
    if len(choices) != 1:
        return body, None
    msg = choices[0].get("message") or {}
    calls = msg.get("tool_calls") or []
    if len(calls) < 2:
        return body, None
    schemas = {t["function"]["name"]: t["function"]["parameters"] for t in definitions}
    entries = []
    for call in calls:
        function = call.get("function") or {}
        name = function.get("name")
        if (
            call.get("type") != "function"
            or name not in READ_ONLY_INSPECTIONS
            or name not in schemas
            or not call.get("id")
        ):
            return body, None
        try:
            args = json.loads(function["arguments"])
        except (ValueError, TypeError, KeyError):
            return body, None
        if not Draft202012Validator(schemas[name]).is_valid(args):
            return body, None
        entries.append({"id": call["id"], "tool": name, "arguments": args})
    if len({e["id"] for e in entries}) != len(entries):
        return body, None
    reply = {**body, "choices": [{**choices[0], "message": {**msg, "tool_calls": calls[:1]}}]}
    return reply, {
        "selected": entries[0],
        "deferred": entries[1:],
        "provider_response_sha256": identity(body),
    }


class Execution(display.Execution):
    __init__ = clone_function(display.Execution.__init__, {**vars(display), "project": project})

    def post(self, route, payload):
        body = super().post(route, payload)
        if route != "/chat/completions" or payload.get("usage_id") != "agent" or not self.runtime:
            return body
        w = self.runtime.prepared.world
        if not w.protocol().get("graph_control"):
            return body
        member = payload["member_id"]
        if not hasattr(w, "pending_inspections"):
            w.pending_inspections = {}
        w.pending_inspections.pop(member, None)
        reply, record = one_inspection(body, payload["wire"].get("tools", []))
        if record:
            record.update(member=member, request_id=payload["request_id"])
            path = (
                self.folder / "read-turns" / (identity([member, payload["request_id"]]) + ".json")
            )
            atomic_write(path, json_bytes(record))
            w.pending_inspections[member] = record
        return reply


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
    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        pending = getattr(self, "pending_inspections", {}).pop(actor, None)
        result = super()._tool_project_action(actor, project_id, tool, arguments, interface_profile)
        if (
            pending
            and pending["selected"]["tool"] == tool
            and pending["selected"]["arguments"] == arguments
        ):
            result = {
                **result,
                "inspection_turn": {
                    "executed": tool,
                    "deferred": pending["deferred"],
                    "next_action": "Only the first inspection ran. Request a deferred inspection on a later turn if it is still useful.",
                },
            }
        return result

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
