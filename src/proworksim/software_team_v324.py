"""Local team handoffs. A draft is a status, never a grant to read another workspace."""

from copy import deepcopy
import json
from types import SimpleNamespace

from . import software_team_v322 as prior
from .software_context_builder_v230 import compact, identity
from .software_team_v315 import Runtime as BaseRuntime, SIGNER, BOUND
from .software_organization_world_v211 import EDIT_TOOLS
from .tool_outcomes import ToolRejection

PROJECT = prior.PROJECT
mid = prior.mid
clone = prior.legacy.base.clone_function
RELEASE_ACTIONS = {"complete_work", "complete_evidence", "fix_patch", "handoff_patch"}
DESCRIPTIONS = {
    "fix_patch": "Share your current changes now. Use task_ids=[] and a message to publish without closing a package. Nonempty IDs must be your own eligible leaves. Only the returned patch_id identifies this publication.",
    "handoff_patch": "Notify a teammate about a real published patch. Use the returned patch_id. Only the author may hand off an unbound patch. Delivery does not merge files.",
    "integrate_patch": "Merge a readable published patch into your workspace. Use an ID in workspace.available. Inspect conflicts and test the resulting version.",
    "complete_work": "Optional closure of your own authored package after a passing check on this version. To share code use fix_patch instead. Omit patch_id to pin automatically. Never type auto or a version as an ID.",
    "complete_evidence": "Optional non-code package closure by its owner. Use all its requirement IDs and your latest passing same-version test_sequence. To report a finding without closure, use send_message.",
    "submit_integration": "Signer only. Submit this workspace now and end every member's work. No arguments. No automatic merge. Neither closure nor approval is required. An empty tree difference fails.",
}
COORDINATION = """
Preserve a live assignment while its producer is finishing or correcting a handoff.
An unpublished draft is private and has unknown quality. Do not assign integration of a
nonexistent patch. Prefer KEEP when an existing producer has a protected next action.
Change only for a concrete uncovered duty, new evidence, conflict, unavailability,
access or resource risk. A changed queue alone is not evidence. Reuse existing links.
Use gap=adequate only with KEEP. For stalled progress choose a supported cause such
as blocked handoff, or uncertain if unknown. Use the exact enum values.
"""


def describe(rows):
    rows = deepcopy(rows)
    for item in rows:
        fn = item.get("function", item)
        name = fn["name"]
        if name in DESCRIPTIONS:
            fn["description"] = DESCRIPTIONS[name]
        if name == "complete_work":
            fn["parameters"]["properties"]["patch_id"]["description"] = (
                "Optional existing patch ID for this package and version. Otherwise omit this field."
            )
        if name in ("complete_work", "complete_evidence"):
            prop = fn["parameters"]["properties"].get("failure_disposition")
            if prop:
                prop["description"] = (
                    "Omit unless resolving real open failure groups. groups takes failure group IDs only, never R1/R2 or package IDs."
                )
    return rows


def next_progress(old, *, version, changed, published, tool, failure):
    """Track one release opportunity per draft sequence and one retry per rejected version."""
    new = dict(
        version=version,
        state="unchanged" if not changed else "published" if published else "unpublished",
    )
    if new["state"] != "unpublished":
        return new
    pending = old.get("state") == "unpublished"
    if pending and old.get("version") == version:
        for key in ("retry_offered", "last_rejection"):
            if key in old:
                new[key] = old[key]
    if failure and (tool in RELEASE_ACTIONS or failure == "model_format_feedback"):
        new["last_rejection"] = failure
        if not new.get("retry_offered"):
            new.update(turn="correct_handoff", retry_offered=True)
    elif not pending and tool in EDIT_TOOLS:
        new["turn"] = "finish_draft"
    return new


def eligible_turn(budget, active, progress):
    if (
        budget["available_tokens"] <= 2 * BOUND
        or min(budget["remaining_attempts"], budget["remaining_decisions"]) <= 1
    ):
        return None
    for reason in ("correct_handoff", "finish_draft"):
        for actor, item in progress.items():
            if actor != SIGNER and actor in active and item.get("turn") == reason:
                return actor
    return None


class Runtime(BaseRuntime):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.prepared.world.handoff_runtime = self

    def progress(self):
        return {m: r["handoff"] for m, r in self.roles.items() if "handoff" in r}

    def protected(self):
        w = self.prepared.world
        active = (
            set(w.organization_active_members())
            - set(self.stopped)
            - set(self.work_ended)
            - set(self.waiting)
        )
        if w.protocol()["terminal"] or self.delivery_window(self.team_budget.snapshot()):
            return None
        return eligible_turn(self.team_budget.snapshot(), active, self.progress())

    def select_next(self):
        if any(p.get("turn") for p in self.progress().values()):
            self.sync_members()
            member = self.protected()
            if member:
                self._selected = self.schedule.choose({member})
                self._selected["selection_basis"] = self.roles[member]["handoff"]["turn"]
                self.cursor = self.labels.index(member)
                self.organization_blocked = False
                return deepcopy(self._selected)
        return super().select_next()

    def strategy_allowance(self):
        allowance = super().strategy_allowance()
        if self.protected():
            # Retain the owner's model turn and a subsequent signing turn.
            return max(
                0, min(allowance, self.team_budget.snapshot()["available_tokens"] - 2 * BOUND)
            )
        return allowance

    def _step(self):
        before = self.opportunities
        outcome = super()._step()
        actor = outcome.get("worker_id")
        if self.opportunities == before or actor not in self.roles or actor == SIGNER:
            return outcome
        old = self.roles[actor].get("handoff", {})
        response = outcome.get("response") or {}
        tool = (outcome.get("decision") or {}).get("action")
        code = ((response.get("error") or {}).get("rejection") or {}).get("code")
        if outcome.get("status") == "model_format_feedback" and old.get("state") == "unpublished":
            code = "model_format_feedback"
        # The scheduler consumes a turn only after the actual member opportunity.
        old.pop("turn", None)
        if (
            tool in EDIT_TOOLS | RELEASE_ACTIONS | {"integrate_patch"}
            or code == "model_format_feedback"
        ):
            world = self.prepared.world
            info = world.candidate_summary(actor)
            ref = info["source_reference"]
            fixed = any(
                p["author"] == actor and p["source_reference"] == ref
                for p in world._software()["patches"].values()
            )
            # Merely receiving a patch does not create a new authored contribution.
            if old.get("state") != "unpublished" and (
                (tool == "integrate_patch" and response.get("ok"))
                or (not old and not (tool in EDIT_TOOLS and response.get("ok")))
            ):
                self.roles[actor].pop("handoff", None)
            else:
                progress = next_progress(
                    old,
                    version=ref["version_id"],
                    changed=bool(info["changed_paths"]),
                    published=fixed,
                    tool=tool,
                    failure=code,
                )
                self.roles[actor]["handoff"] = progress
                self.recorder.record("handoff_progress_v324", deepcopy(progress), worker_id=actor)
        return outcome


def public_progress(rt):
    # Construct by allow-list. Never serialize an internal error, path, diff, note or content digest.
    active = (
        set(rt.prepared.world.organization_active_members()) - set(rt.stopped) - set(rt.work_ended)
    )
    rows = []
    for member, p in rt.progress().items():
        if p["state"] == "unchanged":
            continue
        rows.append(
            dict(
                member=member,
                version=p["version"],
                state=p["state"],
                active=member in active,
                last_rejection=p.get("last_rejection"),
            )
        )
    return dict(members=rows, protected_next=rt.protected())


class World(prior.World):
    def _tool_definitions(self, project_id):
        return describe(super()._tool_definitions(project_id))

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        try:
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        except ToolRejection as exc:
            code = exc.rejection["code"]
            if code == "unknown_task_id":
                self.org_reject(
                    "Unknown package. Copy a current package ID from organization_context.assignments.",
                    code,
                )
            if code == "unknown_published_patch":
                self.org_reject(
                    "No such published patch. Use only a returned ID. For your own edits publish via fix_patch with task_ids=[] and a message. For optional complete_work omit patch_id. Never pass auto.",
                    code,
                )
            if code == "invalid_failure_disposition":
                self.org_reject(
                    "Omit failure_disposition unless addressing real open failure groups. Requirement and work package IDs are not failure groups.",
                    code,
                )
            if tool in RELEASE_ACTIONS and code in {
                "code_authorship_required",
                "work_test_missing",
                "dynamic_owner_required",
                "work_revision_test_required",
                "evidence_cannot_erase_author",
            }:
                self.org_reject(
                    str(exc)
                    + " To share current edits use fix_patch with task_ids=[] and a message. For an observation send_message to a listed recipient. Package closure is optional.",
                    code,
                    **exc.rejection.get("context", {}),
                )
            raise


def choice(response, options, locked):
    result, error, hints = mid.inspect_response(response, options, locked)
    if result and result["gap"] == "adequate" and result["choice"] != "KEEP":
        return None, "adequate_requires_KEEP_or_reconsider_gap", {}
    return result, error, hints


query = clone(mid.query, {**vars(mid), "inspect_response": choice})


class Fit(prior.Fit):
    """Follow a particular duty across unrelated decisions, not a fixed number of steps."""

    def __init__(self):
        super().__init__()
        self.outstanding = {}

    def feedback(self, proposal, rec):
        super().feedback(proposal, rec)
        if rec.get("status") != "CHANGE":
            return
        for op in rec.get("completed", []):
            kind = op["operation"]
            task = op.get("task")
            if task and kind in {"ROLE", "VERIFY", "OWNER", "INTEGRATE"}:
                key = (kind, task, op["member"] if kind in {"ROLE", "INTEGRATE"} else None)
                self.outstanding[key] = {
                    k: op[k] for k in ("operation", "member", "task", "role") if k in op
                }
            elif kind == "REMOVE_ROLE":
                self.outstanding.pop(("ROLE", task, op["member"]), None)

    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        actor = outcome.get("worker_id")
        decision = outcome.get("decision") or {}
        action = decision.get("action")
        args = decision.get("arguments") or {}
        task = args.get("task_id") if isinstance(args, dict) else None
        resp = outcome.get("response") or {}
        feedback = (
            observation
            or resp.get("error")
            or (
                resp.get("ok")
                and action
                in EDIT_TOOLS
                | RELEASE_ACTIONS
                | {
                    "send_message",
                    "integrate_patch",
                    "run_tests",
                    "record_public_check",
                    "staff_wait",
                    "staff_done",
                }
            )
        )
        urgent = bool(getattr(self, "closing", False) or pending or event or resp.get("error"))
        for key, duty in list(self.outstanding.items()):
            row = graph["work"].get(duty["task"])
            inactive = graph["members"].get(duty["member"]) != "live"
            if (
                inactive
                or not row
                or row["completed"]
                or row["children"]
                or (actor == duty["member"] and feedback and (not task or task == duty["task"]))
            ):
                del self.outstanding[key]
        result = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if (
            result
            and not urgent
            and not result.get("public_signal")
            and not result["workload"]["blocked"]
        ):
            result["awaiting_delivery_feedback"] = list(self.outstanding.values())
        return result


def replaces_pending(ops, state):
    trigger = state.get("project_graph", {}).get("trigger") or {}
    for pending in trigger.get("awaiting_delivery_feedback", []):
        for op in ops:
            if pending["task"] != op.get("task") or op.get("role") == "resume_implementation":
                continue
            kind = pending["operation"]
            if (
                kind in {"OWNER", "VERIFY"}
                and kind == op["operation"]
                and pending["member"] != op["member"]
            ):
                return True
            if (
                kind in {"ROLE", "INTEGRATE"}
                and op.get("member") == pending["member"]
                and (
                    op["operation"] == kind
                    and op.get("role") != pending.get("role")
                    or kind == "ROLE"
                    and op["operation"] == "REMOVE_ROLE"
                )
            ):
                return True
    return False


def interrupts(ops, protected, graph):
    """A pending handoff needs the author's session, not a new owner or role."""
    if not protected:
        return False
    work = graph["work"]
    for op in ops:
        action = op["operation"]
        if action in {"PAUSE", "RETIRE"} and op["member"] == protected:
            return True
        if (
            action in {"OWNER", "SPLIT", "MERGE"}
            and work.get(op.get("task"), {}).get("owner") == protected
        ):
            return True
    return False


class Strategy(mid.Strategy):
    _assess = clone(mid.Strategy.assess, {**vars(mid), "query": query})

    def assess(self, state, ask):
        rt = getattr(self.world, "handoff_runtime", None)
        current = public_progress(rt) if rt is not None else dict(members=[], protected_next=None)
        protected = current["protected_next"]
        held = [
            k
            for k, c in state["candidates"].items()
            if interrupts(c["operations"], protected, state["organization_graph"])
            or replaces_pending(c["operations"], state)
        ]
        filtered = (
            dict(state, candidates={k: c for k, c in state["candidates"].items() if k not in held})
            if held
            else state
        )

        def send(wire, phase):
            wire = deepcopy(wire)
            if rt is not None:
                payload = json.loads(wire["messages"][-1]["content"])
                payload["handoff_status"] = current
                wire["messages"][-1]["content"] = compact(payload)
            wire["messages"][0]["content"] += COORDINATION
            return ask(wire, phase)

        decision, trace = self._assess(filtered, send)
        trace[0]["handoff_status"] = current
        trace[0]["deferred_for_handoff"] = held
        return decision, trace

    def apply(self, w, rt, state, decision):
        selected = state["candidates"].get(decision["choice"])
        if selected and (
            interrupts(selected["operations"], rt.protected(), state["organization_graph"])
            or replaces_pending(selected["operations"], state)
        ):
            raise ValueError("Pending handoff or responsibility has not received feedback")
        return super().apply(w, rt, state, decision)


def card(shown, actor, w, rt):
    msg = shown["messages"][-1]
    body = json.loads(msg["content"])
    ctx = body["decision_context"]
    workspace = ctx["workspace"]
    names = {r["function"]["name"] for r in shown["tools"]}
    mine = [
        pid
        for pid, p in w._software()["patches"].items()
        if p["author"] == actor and p["source_reference"] == workspace["version"]
    ]
    ctx["current_publications"] = mine
    body["organization_context"]["scheduling"]["rule"] = (
        "A last signing turn and a protected draft or retry turn take precedence over queued TURN requests."
    )
    if "complete_work" in names:
        ctx["optional_closure"] = dict(
            own_passing_checks=[
                t["test_sequence"]
                for t in workspace["recent_checks"]
                if t["same_source"]
                and t["worker_id"] == actor
                and t["execution_status"] == "PASSED"
            ],
            rule="Only close your own package. Code: complete_work, omit patch_id for automatic pinning. Evidence only: complete_evidence with an actual test_sequence. Neither is required to share or submit.",
        )
    if actor != SIGNER and rt.progress().get(actor, {}).get("last_rejection"):
        ctx["handoff_rejection"] = rt.progress()[actor]["last_rejection"]
    if actor == SIGNER:
        status = public_progress(rt)
        ctx["handoff_status"] = status
        drafts = [
            p["member"] for p in status["members"] if p["state"] == "unpublished" and p["active"]
        ]
        if ctx.get("budget", {}).get("submission_decision") and workspace["changed_count"]:
            # Keep the existing last-turn instruction. Drafts are still visible in handoff_status.
            pass
        elif workspace["available_count"]:
            ctx["next_choice"] = (
                "Check workspace.available before signing. Decide whether to read and integrate a published patch. Submission uses only your current tree."
            )
        elif drafts:
            ctx["next_choice"] = (
                "Unpublished changes at "
                + ", ".join(drafts)
                + ". No automatic merge. Request publication via an available message route or continue your work. You may still end explicitly."
            )
        if not workspace["changed_count"]:
            ctx["next_choice"] = (
                "EMPTY candidate. Submitting now ends the team without a repair. "
                + ctx["next_choice"].removeprefix(
                    "Your candidate is EMPTY. Submission now ends the task without a repair. "
                )
            )
    elif (
        workspace["changed_count"]
        and not mine
        and "fix_patch" in names
        and rt.progress().get(actor, {}).get("state") == "unpublished"
    ):
        ctx["next_choice"] = (
            "Your edits are private. To offer them, call fix_patch with task_ids=[] and a message now. No passing test or package closure is needed. Only the resulting patch ID can be handed off."
        )
    elif mine and "handoff_patch" in names:
        ctx["next_choice"] = (
            "Published. If the signer still needs notification use a real ID from current_publications once. Do not repeat a delivered handoff. Yield when done. Publication is not adoption."
        )
    msg["content"] = compact(body)
    shown["tools"] = describe(shown["tools"])


def workflow(strategy, spec, arm, limit):
    base = prior.workflow(strategy, spec, arm, limit)

    def install(prepared, owner):
        w = base.install(prepared, owner)
        w.__class__ = World

        class Profile(type(owner.membership_profile)):
            runtime_type = Runtime

            def wire_tools(self):
                return describe(super().wire_tools())

        owner.membership_profile = Profile(True)
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = base.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            card(shown, actor, w, rt)
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(shown["messages"][i])
            meta.update(shown_wire=identity(shown), context_version="v324")
        return shown, meta

    class Execution(base.Execution):
        __init__ = clone(
            base.Execution.__init__, {**base.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(base), "install": install, "view": view, "Execution": Execution}
    )
