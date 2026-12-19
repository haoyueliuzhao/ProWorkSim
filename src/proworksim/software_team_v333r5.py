"""Coding surface r7. An opt-in team for new sessions, isolated from active r6 graders."""

from copy import deepcopy
import json
from types import SimpleNamespace

from . import software_team_v329 as prior
from . import software_coding_surface as surface
from . import software_repair_order as orders
from . import software_repair_tools as tools
from . import software_candidate_history as history
from .software_context_builder_v230 import compact
from .software_fixed_organization_clone_v131 import clone_function
from .software_organization_world_v223_1 import library
from .tool_outcomes import ToolRejection

VERSION = "coding-surface-r7"
A, B, C, D = POOL = prior.POOL
BOUND = prior.base.BOUND
construct = prior.construct
opening = prior.opening
policy = prior.policy
project_state = prior.project_state
finalize_decision = prior.finalize_decision
start_wire = prior.start_wire
Fit = prior.Fit
mid = prior.mid
base = prior.base
planning = prior.planning
context = prior.context
graph = prior.graph


def recent(w, actor, ref):
    paths = []
    for e in reversed(w.state["software_events"]):
        if e.get("actor_id") == actor and e["kind"] == "read" and e.get("source_reference") == ref:
            if e.get("path") and e["path"] not in paths:
                paths.append(e["path"])
            if len(paths) == 5:
                break
    return paths


class World(prior.World):
    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        try:
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        except ToolRejection as err:
            context = err.rejection["context"]
            if err.rejection["code"] == "source_path_not_found" and tool in (
                "read_file",
                "search_file",
                "write_file",
                "replace_file",
            ):
                obj, ver, tree = self._bundle(actor, patch_id=arguments.get("patch_id"))
                ref = dict(object_id=obj["artifact_id"], version_id=ver)
                context["existing_paths"] = tools.suggestions(
                    arguments["path"], tree["files"], recent(self, actor, ref)
                )
            raise


def state(w, actor, rt):
    result = surface.state(w, actor, rt)
    result["recent"] = recent(w, actor, w.org_current_identity(actor)["source_reference"])
    result["frontend"] = (
        library.frontend(w.public_test_entry) if getattr(w, "public_test_entry", None) else None
    )
    order = rt.roles[actor].get("repair_order")
    if order:
        result["repair_assigned"] = False
        if order["stage"] != "original_failures_rechecked" and set(order["packages"]).intersection(
            result["editable"]
        ):
            result["repair_order"] = orders.display(w, order)
    return result


class Strategy(prior.Strategy):
    def apply(self, w, rt, state, decision):
        result = super().apply(w, rt, state, decision)
        for op in result.get("completed", []):
            if op["operation"] == "TURN" and op.get("role") == "repair_candidate":
                role = rt.roles[op["member"]]
                if role.get("repair_order", {}).get("id") == op["signal"]:
                    continue
                order = role["repair_order"] = orders.assign(w, rt, op)
                rt.recorder.record(
                    "repair_assigned_r7", orders.public(order), worker_id=op["member"]
                )
        return result

    def assess(self, state, ask):
        rt = self.world.handoff_runtime

        def progress(wire, phase):
            body = json.loads(wire["messages"][-1]["content"])
            if "decision_state" in body:
                body["decision_state"]["repair_progress"] = [
                    orders.public(r["repair_order"])
                    for r in rt.roles.values()
                    if r.get("repair_order")
                ]
                body["repair_rule"] = (
                    "Check repair_progress. An assignment, a rejected tool and a passing unrelated test do not prove repair. Allow one pending correction before replacing its editor."
                )
                wire["messages"][-1]["content"] = compact(body)
            return ask(wire, phase)

        return super().assess(state, progress)


class Runtime(prior.CandidateRuntime):
    def correction(self):
        w = self.prepared.world
        budget = self.team_budget.snapshot()
        if (
            budget["available_tokens"] <= 2 * BOUND
            or min(budget["remaining_attempts"], budget["remaining_decisions"]) < 2
            or w.protocol()["terminal"]
            or self.delivery_window(budget)
        ):
            return None
        active = (
            set(w.organization_active_members())
            - set(self.stopped)
            - set(self.work_ended)
            - set(self.waiting)
        )
        for m, r in self.roles.items():
            order = r.get("repair_order")
            if (
                order
                and order["correction"] == "pending"
                and m in active
                and history.share_state(w, m)["version"]
                == order.get("last_version", order["start_version"])
                and set(order["packages"]).intersection(w._editable_packages(m))
            ):
                return m
        return None

    def protected(self):
        return self.correction() or super().protected()

    def select_next(self):
        if any(
            r.get("repair_order", {}).get("correction") == "pending" for r in self.roles.values()
        ):
            self.sync_members()
            m = self.correction()
            if m:
                self._selected = self.schedule.choose({m})
                self._selected["selection_basis"] = "correct_repair_arguments"
                self.cursor = self.labels.index(m)
                self.organization_blocked = False
                return deepcopy(self._selected)
        return super().select_next()

    def _step(self):
        before = self.opportunities
        outcome = super()._step()
        actor = outcome.get("worker_id")
        if self.opportunities == before:
            return outcome
        for m, r in self.roles.items():
            order = r.get("repair_order")
            if not order:
                continue
            if m == actor:
                orders.advance(order, self.prepared.world, outcome)
            elif order["correction"] == "pending":
                order["correction"] = "expired"
                order.pop("private_hint", None)
            else:
                continue
            self.recorder.record("repair_progress_r7", orders.public(order), worker_id=m)
        return outcome


class Port(prior.observation.CodingPort):
    def observe(self):
        return dict(super().observe(), profile=VERSION, interface_revision=VERSION)


# Bind only this team's factory. Imports in model workers or graders for r6 stay unchanged.
coding = SimpleNamespace(
    **{**vars(surface), "VERSION": VERSION, "state": state, "project": tools.wire}
)
workflow = clone_function(
    prior.workflow,
    {
        **vars(prior),
        "coding": coding,
        "World": World,
        "CandidateRuntime": Runtime,
        "catalog": tools,
        "observation": SimpleNamespace(CodingPort=Port),
    },
)
