"""Current operating instructions and role-valid tools on the final provider wire."""

from copy import deepcopy

from .software_context_builder_v230 import compact, identity, object_text
from .software_fixed_organization_clone_v131 import clone_function
from .software_graph_controller_v228 import ORGANIZING
from .software_organization_v232 import Endpoint, OrganizationExecution
from .software_osa_delivery_ready import ready_context
from .software_workflow_v261 import VIEWS
from .software_fair_delivery_v245 import NOTICE

HIDDEN = (ORGANIZING - {"assign_verification"}) | (set(VIEWS.values()) - {"dynamic_status"})
PREFIX = "Common real-work prefix, before any intervention assignment."
END = "This prefix shares the eventual 5M task budget; it is not an extra budget or a scoring run."
OLD = "Two actual members, private workspaces, original public task, shared 5M budget."
CURRENT = (
    "The active organization assigns packages, duties and channels. Use dynamic_status for the current "
    "organization, package readiness or delivery. Coordinate through a work channel or send a general "
    "root_goal message. Independently review other authors' contributions when required. Use real public "
    "tests on the exact version. Only the delivery owner explicitly submits."
)
FULL = (
    " A first edit binds your sole ready code package; choose begin_work when several are ready. "
    "record_public_check accepts the executed test receipt. With a passing current version, complete_work "
    "can pin it, and submit_integration can pin and register your authored work. Inspect submitted/delivery_id. "
    "A scoped channel request is not yet a delivered message. Explicitly resend after a grant."
)
BASIC = " Select your package with begin_work before editing. Pin and complete owned work before submission."


def project(raw, actor, role, version, history, peers, full):
    if role not in {"worker", "condenser"}:
        return ready_context(raw, actor, role, version, history)
    wire = deepcopy(raw)
    current = CURRENT + (FULL if full else BASIC)
    for msg in wire["messages"]:
        text = msg.get("content")
        if msg.get("role") != "user" or not isinstance(text, str):
            continue
        if text.endswith(NOTICE):
            msg["content"] = text[: -len(NOTICE)] + current
            continue
        if text.startswith(PREFIX) and END in text:
            _, _, suffix = text.partition(END)
            msg["content"] = "Historical initialization is complete. " + current + suffix
            continue
        if text.startswith("[Derived private history summary"):
            marker, nl, body = text.partition("\n")
            if nl:
                msg["content"] = (
                    marker
                    + "\nHistorical notes below may describe superseded workflow instructions. Current authority: "
                    + current
                    + "\n"
                    + body
                )
            continue
        prefix = "Work observation: " if text.startswith("Work observation: ") else ""
        obj = object_text(text[len(prefix) :])
        if not isinstance(obj, dict):
            continue
        changed = False
        if isinstance(obj.get("role_task"), str):
            parts = obj["role_task"].split("\n\n")
            while parts and parts[0].startswith(
                (OLD, "You are a coding worker in a managed team.")
            ):
                parts.pop(0)
                changed = True
            if changed:
                obj["role_task"] = current + "\n\n" + "\n\n".join(parts)
        obs = obj.get("observation")
        if isinstance(obs, dict) and "dynamic_contract" in obs:
            obs["dynamic_contract"] = current
            navigation = obs.get("tool_navigation")
            if isinstance(navigation, dict):
                for key, v in navigation.items():
                    if isinstance(v, str) and v in VIEWS.values() and v != "dynamic_status":
                        navigation[key] = (
                            "dynamic_status(view="
                            + next(k for k, n in VIEWS.items() if n == v)
                            + ")"
                        )
            for action in obs.get("delivery_readiness", {}).get("next_actions", []):
                name = action.get("tool")
                if name in VIEWS.values() and name != "dynamic_status":
                    action["tool"] = "dynamic_status"
                    action["arguments"] = {
                        **action.get("arguments", {}),
                        "view": next(k for k, n in VIEWS.items() if n == name),
                    }

            changed = True
        if changed:
            msg["content"] = prefix + compact(obj)
    visible = []
    for t in wire.get("tools", []):
        f = t["function"]
        if f["name"] in HIDDEN:
            continue
        for key, p in f["parameters"].get("properties", {}).items():
            if key in {"recipient", "to_member", "reviewer", "peer"} and "enum" in p:
                p["enum"] = [m for m in p["enum"] if m in peers and m != actor]
                if not p["enum"]:
                    break
        else:
            visible.append(t)
    if "tools" in wire:
        wire["tools"] = visible
    shown, manifest = ready_context(wire, actor, role, version, history)
    manifest.update(
        original_wire=identity(raw),
        normalized_wire=identity(wire),
        workflow_view="full" if full else "display",
    )
    for item, msg in zip(manifest["items"], raw["messages"]):
        item["normalized_source_hash"] = item["source_hash"]
        item["source_hash"] = identity(msg)
    return shown, manifest


class Execution(OrganizationExecution):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        def context(raw, actor, role, version, history):
            world = self.runtime.prepared.world if self.runtime else None
            if not world or not world.protocol().get("graph_control"):
                return ready_context(raw, actor, role, version, history)
            peers = (
                set(world.live_members())
                - set(world.control()["paused"])
                - set(self.runtime.stopped)
                - set(self.runtime.work_ended)
            )
            return project(raw, actor, role, version, history, peers, world.full_workflow)

        post = clone_function(
            Endpoint.post, {**Endpoint.post.__globals__, "checked_context": context}
        )
        self.worker.post = post.__get__(self.worker)
