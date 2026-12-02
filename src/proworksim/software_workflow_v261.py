"""Managed coding workflow. Bind facts in the executor, leave decisions with their authors."""

from copy import deepcopy

from . import software_membership_v247 as membership
from .software_graph_controller_v228 import PROJECT
from .software_organization_patch_v247 import sha
from .software_organization_world_v211 import EDIT_TOOLS
from .tool_outcomes import ToolRejection
from .work_interface import _schema_errors

VIEWS = {
    "current": "dynamic_status",
    "package": "work_readiness",
    "organization": "org_status",
    "submission": "delivery_status",
    "checklist": "delivery_checklist",
    "delivery": "delivery_readiness",
}
ROUTING = ("send_message", "handoff_patch")


def declarations(rows, full):
    rows = deepcopy(rows)
    for row in rows:
        tool = row.get("function", row)
        name, schema = tool["name"], tool["parameters"]
        if name == "dynamic_status":
            tool["description"] = (
                "Inspect current duties, a named package, the organization or delivery. Package view requires task_id."
            )
            schema["properties"].update(
                view={"type": "string", "enum": list(VIEWS)},
                task_id={"type": "string", "minLength": 1},
                after_sequence={"type": "integer", "minimum": 0},
                limit={"type": "integer", "minimum": 1, "maximum": 32},
            )
        if full and name == "record_public_check":
            tool["description"] = (
                "Describe the public behavior checked. Select your exact test receipt if several qualify; a unique executed file is bound automatically. Use a reported path or test node to disambiguate."
            )
            schema["required"] = ["requirement_id", "public_input", "expected_result"]
        if full and name == "submit_integration":
            tool["description"] = (
                "Explicitly submit the current tested integration. The executor pins eligible authored work and records its completion. Outstanding external obligations are returned for action."
            )
        if full and name == "complete_work":
            schema["required"] = ["task_id"]
            tool["description"] = (
                "Complete your authored work on its current passing version. Omit patch_id to reuse or publish that version."
            )
        if name in ROUTING:
            status = (
                " A missing channel is requested from OSA; resend after the grant."
                if full
                else " Use root_goal for general coordination."
            )
            tool["description"] = (
                tool["description"].replace("org_status", "dynamic_status") + status
            )
    return rows


class Profile(membership.Profile):
    def __init__(self, full):
        self.full = full

    def wire_tools(self):
        return declarations(super().wire_tools(), self.full)


class ViewWorld(membership.World):
    full_workflow = False

    def _tool_definitions(self, project_id):
        return declarations(super()._tool_definitions(project_id), self.full_workflow)

    def _validate_arguments(self, tool, args):
        schema = next(
            row["parameters"] for row in self._tool_definitions(PROJECT) if row["name"] == tool
        )
        errors = _schema_errors(schema, args)
        if errors:
            self.org_reject("; ".join(errors), "public_argument_schema")

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if tool == "dynamic_status" and arguments:
            self._validate_arguments(tool, arguments)
            view = arguments.get("view", "package" if "task_id" in arguments else "current")
            if (view == "package") != ("task_id" in arguments):
                self.org_reject(
                    "Supply task_id exactly for the package view.", "status_view_arguments"
                )
            if view != "organization" and ("after_sequence" in arguments or "limit" in arguments):
                self.org_reject(
                    "Pagination applies to the organization view.", "status_view_arguments"
                )
            tool = VIEWS[view]
            arguments = {k: v for k, v in arguments.items() if k != "view"}
        return super()._tool_project_action(actor, project_id, tool, arguments, interface_profile)


class World(ViewWorld):
    full_workflow = True

    def available_workers(self):
        return set(self.live_members()) - set(self.control()["paused"])

    def _work_link(self, tid, actor, peer):
        if actor == peer or not {actor, peer} <= self.available_workers():
            return False
        if super()._work_link(tid, actor, peer):
            return True
        package = self.dynamic()["work"].get(tid)
        if not package:
            return False
        participants = {self._task(tid)["owner"], package["reviewer"]}
        participants.update(m for task, m, _ in self.control()["roles"].values() if task == tid)
        duty = (self.protocol().get("graph_control") or {}).get("duties", {}).get(tid, {})
        if duty.get("status") == "pending":
            participants.update([duty.get("owner"), duty.get("recipient")])
        return {actor, peer} <= participants

    def _request_link(self, actor, tool, args):
        peer = args["recipient" if tool == "send_message" else "to_member"]
        self._available_recipient(actor, peer)
        if peer not in self.available_workers() or actor == peer:
            self.org_reject("Select a different active member.", "recipient_unavailable")
        pid = args.get("patch_id")
        scopes = [args["task_id"]] if not pid else sorted(self._patch(pid)["task_snapshots"])
        if not scopes or any(t not in self.dynamic()["work"] for t in scopes):
            self.org_reject(
                "Select an existing work package or root_goal for a general message.",
                "unknown_work_scope",
            )
        if pid:
            self._bundle(actor, patch_id=pid)
            if self._patch(pid)["author"] != actor or not self._artifact_current(self._patch(pid)):
                self.org_reject(
                    "Select your current published candidate.", "invalid_handoff_candidate"
                )
        key = sha([actor, peer, scopes, tool, pid])[:20]
        requests = self.control().setdefault("channel_requests", {})
        if key not in requests:
            requests[key] = dict(
                id=key,
                status="pending",
                sender=actor,
                recipient=peer,
                tasks=scopes,
                tool=tool,
                patch_id=pid,
            )
            self._event_dynamic(actor, "channel_requested", **requests[key])
        return dict(
            channel_request=deepcopy(requests[key]),
            delivered=False,
            next_action="Resend after the channel is granted. Use send_message with task_id=root_goal for an immediate general message.",
        )

    def _action_dynamic_status(self, actor, project_id):
        result = super()._action_dynamic_status(actor, project_id)
        result["channel_requests"] = [
            deepcopy(r)
            for r in self.control().get("channel_requests", {}).values()
            if actor in (r["sender"], r["recipient"])
        ]
        return result

    def _guard(self, actor, project_id):
        if project_id != PROJECT or actor not in self.available_workers():
            self.org_reject("Active project member required.", "dynamic_identity")
        if getattr(self, "fixed_candidates_closed", False) or self.protocol()["terminal"]:
            self.org_reject("The episode is closed.", "episode_terminal")
        if getattr(self, "require_scheduled_actions", False) and self.scheduled_member != actor:
            self.org_reject("A scheduled action is required.", "fixed_organization_schedule")
        if self.protocol().get("proposal") and self.protocol().get("choice") is None:
            self.org_reject(
                "Initial organization decision is pending.", "explicit_arrangement_choice_required"
            )

    def _editable_packages(self, actor):
        eligible = []
        for tid, row in self.dynamic()["work"].items():
            if (
                row["children"]
                or row["completion"]
                or self._task(tid)["owner"] != actor
                or row["reviewer"] == actor
            ):
                continue
            ready = self._action_work_readiness(actor, PROJECT, tid)
            if ready["ready"] and ready["mode"] != "evidence":
                eligible.append(tid)
        return eligible

    def _test_paths(self, actor, event):
        _, _, bundle = self._bundle(actor, reference=event["source_reference"])
        selection = event.get("public_test_selection") or {}
        ids = {
            t["test_id"]
            for group in (event.get("groups") or {}).values()
            for t in group.get("tests", [])
            if isinstance(t.get("test_id"), str)
        }
        names = ids | {t for t in selection.get("targets", []) if isinstance(t, str)}
        return sorted(
            {s.split("::", 1)[0].removeprefix("./") for s in names} & bundle["files"].keys()
        )

    def _check_arguments(self, actor, args):
        seq = args.get("test_sequence")
        identity = self.org_current_identity(actor)
        events = [
            e
            for e in self.state["software_events"]
            if e["kind"] == "test" and e["actor_id"] == actor and e.get("executed") is True
        ]
        if seq is not None:
            events = [e for e in events if e["sequence"] == seq]
        else:
            events = [
                e
                for e in events
                if all(
                    e.get(k) == identity[k]
                    for k in ("source_reference", "files_sha256", "entry_metadata_sha256")
                )
            ]
        if len(events) != 1:
            self.org_reject(
                "Choose your executed test receipt.",
                "select_test_receipt",
                available_sequences=[e["sequence"] for e in events][-12:],
            )
        event = events[0]
        paths = self._test_paths(actor, event)
        path = args.get("check_path", "").split("::", 1)[0].strip().removeprefix("./")
        if not path and len(paths) == 1:
            path = paths[0]
        if not path or path not in paths:
            self.org_reject(
                "Choose a file from this receipt's reported tests or explicit selection.",
                "select_test_file",
                test_sequence=event["sequence"],
                available_paths=paths[:30],
            )
        return {**args, "test_sequence": event["sequence"], "check_path": path}

    def _fixed_for(self, actor, tids, message):
        current = self.org_current_identity(actor)
        for p in reversed(list(self._software()["patches"].values())):
            if (
                p["author"] == actor
                and set(tids) <= p["task_snapshots"].keys()
                and self.org_patch_identity(p["patch_id"]) == current
                and self._artifact_current(p)
            ):
                self._task_revisions(p)
                return p["patch_id"]
        return self._action_fix_patch(actor, PROJECT, tids, message)["patch_id"]

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if tool in EDIT_TOOLS and not self.dynamic()["active_work"].get(actor):
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            eligible = self._editable_packages(actor)
            if len(eligible) != 1:
                self.org_reject(
                    "Choose one ready package using begin_work. Inspect dynamic_status for any dependency.",
                    "dynamic_work_context_required",
                    eligible_packages=eligible,
                )
            self._action_begin_work(actor, project_id, eligible[0])
        elif tool == "record_public_check":
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            arguments = self._check_arguments(actor, arguments)
        elif tool == "complete_work" and "patch_id" not in arguments:
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            tid = arguments["task_id"]
            package = self._owned_leaf(actor, tid)
            if actor not in package["authors"]:
                self.org_reject(
                    "Complete a non-code product with its real evidence.",
                    "code_authorship_required",
                )
            self._fresh_test(actor, self.org_current_identity(actor), [tid], must_pass=True)
            arguments = {
                **arguments,
                "patch_id": self._fixed_for(actor, [tid], "Complete tested authored work"),
            }
        if tool in ROUTING:
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            peer = arguments.get("to_member", arguments.get("recipient"))
            if peer not in self.available_workers() or peer == actor:
                self.org_reject("Select another active member.", "recipient_unavailable")
        try:
            result = super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        except ToolRejection as exc:
            if (
                tool in ROUTING
                and exc.rejection["code"] == "dynamic_collaboration_required"
                and self.protocol().get("graph_control")
            ):
                return self._request_link(actor, tool, arguments)
            raise
        if tool in {"run_tests", "run_patch_review_tests"} and result.get("executed"):
            event = next(
                (
                    e
                    for e in reversed(self.state["software_events"])
                    if e["kind"] == "test"
                    and e["actor_id"] == actor
                    and e.get("source_reference") == result.get("source_reference")
                ),
                None,
            )
            if event:
                result["test_receipt"] = {
                    "test_sequence": event["sequence"],
                    "source_reference": event["source_reference"],
                    "paths": self._test_paths(actor, event)[:30],
                }
        return result

    def _handoff_to(self, patch, actor):
        return any(
            e["kind"] == "handoff"
            and e["actor_id"] == patch["author"]
            and e.get("recipient") == actor
            and e.get("patch_id") == patch["patch_id"]
            for e in self.state["software_events"]
        )

    def _review_scopes(self, actor, patch):
        if patch["author"] == actor:
            return {}
        scopes = {}
        for tid in patch["task_snapshots"]:
            w = self.dynamic()["work"][tid]
            epoch = self.control().get("review_bases", {}).get(tid)
            if w["reviewer"] == actor:
                if actor not in w["authors"]:
                    scopes[tid] = "assigned"
                elif (
                    epoch
                    and epoch["predecessor"] == actor
                    and epoch["successor"] == patch["author"]
                    and epoch["patch"] in patch["included_patch_ids"]
                    and epoch["work_epoch"] == self.epoch(tid)
                    and self.org_patch_identity(epoch["patch"])["files_sha256"]
                    != patch["files_sha256"]
                ):
                    scopes[tid] = "successor_delta"
            if (
                tid not in scopes
                and len(patch["task_snapshots"]) == 1
                and set(w["authors"]) == {patch["author"]}
                and self._task(tid)["owner"] == patch["author"]
                and self._handoff_to(patch, actor)
            ):
                scopes[tid] = "handover_base"
        return scopes

    def _integration_base_reference(self, actor, patch):
        # A returning successor patch descends from the predecessor's exact, reviewed handover.
        # Use that known common ancestor. Other merges keep the normal conflict rules.
        bases = {
            b["patch"]
            for t, b in self.control().get("review_bases", {}).items()
            if t in patch["task_snapshots"]
            and b["predecessor"] == actor
            and b["successor"] == patch["author"]
            and b["patch"] in patch["included_patch_ids"]
            and b["work_epoch"] == self.epoch(t)
        }
        if len(bases) == 1:
            return self._patch(bases.pop())["source_reference"]
        return super()._integration_base_reference(actor, patch)

    def _require_patch_review_assignment(self, actor, patch):
        if not self._review_scopes(actor, patch):
            self.org_reject(
                "Review your assigned contribution or an exact handover addressed to you.",
                "dynamic_self_review",
            )

    def _review_permission(self, actor, patch_id):
        patch = self._patch(patch_id)
        self._bundle(actor, reference=patch["source_reference"])
        self._require_patch_review_assignment(actor, patch)
        if not self._artifact_current(patch):
            self.org_reject("This candidate predates a reopened package.", "stale_work_revision")
        self._task_revisions(patch)
        return patch

    def _action_open_patch_review(self, actor, project_id, patch_id):
        result = super()._action_open_patch_review(actor, project_id, patch_id)
        scopes = self._review_scopes(actor, self._patch(patch_id))
        return {
            **result,
            "reviewed_tasks": scopes,
            "review_base_patches": {
                t: self.control()["review_bases"][t]["patch"]
                for t, kind in scopes.items()
                if kind == "successor_delta"
            },
        }

    def _event(self, actor, kind, **facts):
        if kind == "organization_v141:candidate_reviewed":
            facts["reviewed_tasks"] = self._review_scopes(actor, self._patch(facts["patch_id"]))
        return super()._event(actor, kind, **facts)

    def _action_org_review_patch(self, actor, project_id, patch_id, decision, reason):
        row = super()._action_org_review_patch(actor, project_id, patch_id, decision, reason)
        scopes = self._review_scopes(actor, self._patch(patch_id))
        self.org_state()["reviews"][-1]["reviewed_tasks"] = scopes
        return {**row, "reviewed_tasks": scopes}

    def _review_for_completion(self, tid):
        w = self.dynamic()["work"][tid]
        c = w["completion"]
        if not c or c.get("kind") != "code" or not self._completion_current(tid):
            return super()._review_for_completion(tid)
        patch = self._patch(c["patch_id"])
        row = next(
            (
                r
                for r in reversed(self.org_state()["reviews"])
                if r["patch_id"] == c["patch_id"]
                and r["actor_id"] == w["reviewer"]
                and tid in r.get("reviewed_tasks", patch["task_snapshots"])
            ),
            None,
        )
        return row if self._decision_is_current(row, patch) else None

    def handover_base_review(self, tid, patch_id, successor):
        p = self._patch(patch_id)
        row = self._decision(p, reviewer=successor)
        if (
            row
            and row["patch_id"] == patch_id
            and row["decision"] == "accept"
            and tid in row.get("reviewed_tasks", {})
            and self._decision_is_current(row, p)
        ):
            return row["review_id"]
        return None

    def _action_submit_integration(self, actor, project_id, message=""):
        if actor != membership.POOL[0] or self._conflicts(actor):
            return super()._action_submit_integration(actor, project_id, message)
        work = self.dynamic()["work"]
        own = [
            t
            for t, w in work.items()
            if not w["children"]
            and not w["completion"]
            and self._task(t)["owner"] == actor
            and actor in w["authors"]
            and self.dynamic()["modes"].get(t) != "evidence"
        ]
        self._fresh_test(actor, self.org_current_identity(actor), own, must_pass=True)
        if own:
            patch = self._fixed_for(actor, own, message or "Pin tested authored work")
            for t in own:
                self._action_complete_work(actor, project_id, t, patch)
        check = self._action_delivery_checklist(actor, project_id)
        # Commit actual intermediate evidence so a reviewer can act on this very patch.
        if not check["package_chain_ready"]:
            return dict(
                submitted=False,
                package_chain=check,
                next_actions=self._action_delivery_readiness(actor, project_id)["next_actions"],
            )
        scopes = [p["task_id"] for p in check["packages"] if p["owner"] == actor]
        self._fixed_for(actor, scopes, message or "Pin tested final integration")
        return super()._action_submit_integration(actor, project_id, message)


def install(prepared, owner, *, full=True):
    w = membership.install(prepared, owner)
    w.__class__ = World if full else ViewWorld
    owner.membership_profile = Profile(full)
    return w
