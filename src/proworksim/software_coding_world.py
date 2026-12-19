"""Coding execution and access control. OSA planning and SDK setup live outside the world."""

from copy import deepcopy
import re
from time import perf_counter
from . import software_team_v328_3 as base
from . import software_worker_feedback as feedback
from . import software_organization_context_v313 as context
from . import software_organization_patch_v247 as graph
from .software_adaptive_opening import POOL as OPENING_POOL
from .software_candidate_finish import SIGNER
from .software_benchmark_state_cache_v054 import _identity
from . import software_coding_router as router
from . import software_candidate_history as versions
from . import software_repair_cycle as repair
from . import software_coding_observation as observation
from . import software_coding_work as work
from . import software_peer_integrity as peers
from . import software_team_v321 as editing
from . import software_team_v327 as history
from . import software_team_v328_1 as diagnostic
from . import software_live_fit_v310 as live

POOL = (*OPENING_POOL, "member_004")


def statement(event, history, ref):
    """Only a dispatched public message may supply text. Provenance is never self-certified."""
    body = event.get("body") or ""

    def field(name):
        m = re.search(r"(?im)^\s*" + name + r"\s*[:：]\s*([^\n]{1,260})", body)
        return m[1] if m else None

    return dict(
        sequence=event["sequence"],
        producer=event["actor_id"],
        recipient=event["recipient"],
        work_package=event.get("task_id"),
        source_version=event.get("fixed_reference") or ref,
        hypothesis=field("Finding") or body[:260],
        claimed_support=field("Evidence"),
        counterevidence=field("Counterexample"),
        uncertainty=field("Uncertainty") or "not stated",
        independence="prior_peer_signal"
        if history.get("first_peer_signal")
        else "no_prior_signal_recorded",
        first_observation_before_exchange=any(
            (history.get(key) or {}).get("prior_to_exchange")
            for key in ("first_read", "first_executed_test", "first_edit")
        ),
        availability="delivered_to_recipient",
        status="member_claim",
        binding=(event.get("receipt_binding") or {}).get("mode"),
        tests=sorted(
            {c["test_sequence"] for c in (event.get("receipt_binding") or {}).get("checks", [])}
        ),
    )


def annotate_receipt(self, event, report, row):
    if (
        not event.get("executed")
        or event.get("passed")
        or row.get("execution_status") == "ZERO_CASES"
    ):
        return row
    actor = event["actor_id"]
    report_id = (report or {}).get("report_id") or row.get("test_id")
    record = self._software()["test_reports"].get(report_id)
    hints = row["diagnostic"].get("failure_hints")
    if hints and (not record or "read_test_result" in hints["examples"][0]):
        return row
    if record and (
        record["actor_id"] != actor
        or record["event_identity"]["test_event_sequence"] != row["test_sequence"]
        or record["visible_result"]["source_reference"] != row["source_reference"]
    ):
        raise ValueError("Public report origin changed")
    if record:
        row["test_id"] = report_id
    # Rank only against the tested source. A later edit must never change earlier feedback.
    tree = self._bundle(actor, reference=row["source_reference"])[2]
    baseline = self._bundle(actor, baseline=True)[2]
    changed = [p for p in tree["files"] if tree["files"][p] != baseline["files"].get(p)]
    feedback.annotate(
        row,
        event.get("public_execution") or {},
        changed,
        record,
        entry=getattr(self, "public_test_entry", None),
        tree=tree,
    )
    return row


class World(live.World):
    """Coding session. Retain the checked source store, scheduler and OSA transitions."""

    coding_products = True
    member_pool = POOL
    signer_conflict_repair = SIGNER
    _conflicts = peers.World._conflicts
    _action_write_file = editing.World._action_write_file
    _latest_same_version_test = base.World._latest_same_version_test
    _action_work_readiness = work.readiness
    _dependency_gaps = work.gaps

    def _tool_enabled(self, project_id, tool):
        if project_id != base.PROJECT:
            return super()._tool_enabled(project_id, tool)
        return tool in self.catalog.world

    def org_current_identity(self, actor):
        metrics = self._version_identity_metrics
        start = perf_counter()
        try:
            return self._source_identity(actor, metrics)
        finally:
            metrics["seconds"] += perf_counter() - start

    def _source_identity(self, actor, metrics):
        # Never use a primary-workspace digest for a review or evidence view.
        if getattr(self, "_read_only_review_focus", None) or getattr(
            self, "_evidence_test_focus", None
        ):
            metrics["misses"] += 1
            return super().org_current_identity(actor)
        obj, version = self._object(actor, base.PROJECT, alias=actor)
        path = self.store.version_path(obj, version)
        stamp = _identity(path)
        key = (actor, obj["artifact_id"], version, obj["versions"][version]["sha256"], stamp)
        cache = self._version_identity_cache
        if key in cache and _identity(path) == stamp:
            cache.move_to_end(key)
            metrics["hits"] += 1
            return deepcopy(cache[key])
        metrics["misses"] += 1
        value = super().org_current_identity(actor)
        if _identity(path) == stamp and value["source_reference"] == dict(
            object_id=obj["artifact_id"], version_id=version
        ):
            cache[key] = deepcopy(value)
            while len(cache) > 256:
                cache.popitem(last=False)
        return value

    def _tool_definitions(self, project_id):
        if project_id != base.PROJECT:
            return super()._tool_definitions(project_id)
        return deepcopy(list(self.catalog.world.values()))

    def _validate_arguments(self, tool, args):
        self.catalog.validate(self, tool, args)

    def _action_dynamic_status(self, actor, project_id, view=None, **args):
        view = view or ("package" if "task_id" in args else "current")
        if view == "package":
            return self._action_work_readiness(actor, project_id, args["task_id"])
        if view == "organization":
            return self._action_org_status(actor, project_id, **args)
        return observation.status(self, actor)

    def _organization_overview(self, actor=None):
        return graph.snapshot(self) if actor is None else context.current(self, actor)

    def _closing_steps(self, actor):
        return dict(signer=SIGNER, terminal=self.protocol()["terminal"])

    def _action_delivery_readiness(self, actor, project_id):
        return observation.readiness(self, actor)

    def _action_begin_work(self, actor, project_id, task_id):
        result = super()._action_begin_work(actor, project_id, task_id)
        work.record_start(self, actor, task_id)
        return result

    def _action_complete_work(self, actor, project_id, task_id, patch_id=None):
        return work.complete(self, actor, project_id, task_id, patch_id)

    def _completion_current(self, tid):
        c = self.dynamic()["work"][tid]["completion"]
        if c and "confirmed_scope" in c and work.scope_key(self, tid) != c["confirmed_scope"]:
            return False
        return super()._completion_current(tid)

    def confirmed_prerequisites(self, actor, snapshots):
        for tid in snapshots:
            if self._dependency_gaps(actor, tid):
                self.org_reject(
                    "Use current prerequisites before binding a publication.",
                    "prerequisite_changed",
                )
            yield from self._task(tid)["dependency_revisions"].items()

    can_retest = repair.retest_allowed

    def _require_patch_review_assignment(self, actor, patch):
        if not self.can_retest(actor, patch):
            self.org_reject(
                "Choose an accessible current publication by a peer.", "dynamic_self_review"
            )

    def _action_open_patch_review(self, actor, project_id, patch_id):
        result = super()._action_open_patch_review(actor, project_id, patch_id)
        result["next_actions"] = ["read_file with patch_id", "run_patch_review_tests"]
        result["purpose"] = "Read-only public check. No approval, merge or work completion."
        return result

    def _action_fix_patch(self, actor, project_id, task_ids, message):
        source = self.org_current_identity(actor)["source_reference"]
        try:
            result = super()._action_fix_patch(actor, project_id, task_ids, message)
        except ValueError as exc:
            if str(exc) != "No changed entry to publish":
                raise
            self.org_reject(
                "Nothing changed. Inspect the source or share a finding.", "empty_publication"
            )
        pid = result["patch_id"]
        if result["source_reference"] != source or self._patch(pid)["author"] != actor:
            raise ValueError("Publication source or author changed")
        if not task_ids:
            work.published(self, actor, pid)
        result.update(binding="owned" if task_ids else "unbound", completes_work=False)
        return result

    def _action_integrate_patch(self, actor, project_id, patch_id, structure=None):
        if structure is None:
            return super()._action_integrate_patch(actor, project_id, patch_id)
        choices = repair.resolve_structure(self, actor, patch_id, structure)
        self._structural_resolution = choices
        try:
            result = super()._action_integrate_patch(actor, project_id, patch_id)
        finally:
            del self._structural_resolution
        result.update(structural_choices=choices, requires_fresh_check=True)
        return result

    def _integration_base_reference(self, actor, patch):
        ref = super()._integration_base_reference(actor, patch)
        if ref != patch["base_reference"]:
            return ref
        return history.predecessor(
            self.state["software_events"],
            self._software()["patches"],
            self._bundle(actor)[2],
            patch,
        )

    def _request_link(self, actor, tool, args):
        if not self.has_osa:
            self.org_reject(
                "Choose a shared package or root_goal for a general message.",
                "fixed_route_unavailable",
                available_task_ids=editing.routes(self, actor, args["recipient"]).get(
                    args["recipient"], []
                ),
            )
        return super()._request_link(actor, tool, args)

    def test_receipt(self, event, patch_id=None, report=None):
        row = super().test_receipt(event, patch_id, report)
        if "diagnostic" not in row:
            row["diagnostic"] = history.test_status(event.get("public_execution") or {})
        row["diagnostic"] = diagnostic.diagnosis(row)
        base.clear_empty_check(self, row)
        if "test_basis" not in row:
            tree = self._bundle(event["actor_id"], reference=row["source_reference"])[2]
            row["test_basis"] = versions.test_basis(
                tree, self._bundle(event["actor_id"], baseline=True)[2], row.get("selected_files")
            )
            self.audit_state()["tests"][str(row["test_sequence"])]["test_basis"] = row["test_basis"]
        return annotate_receipt(self, event, report, row)

    def _check_arguments(self, actor, args):
        return super()._check_arguments(actor, base.current_check(self, actor, args))

    def _fresh_test(self, actor, identity, tids, *, must_pass=False):
        event = super()._fresh_test(actor, identity, tids, must_pass=must_pass)
        return base.checked_test(self, actor, identity, event, must_pass)

    def _action_replace_file(self, actor, project_id, path, old, new):
        try:
            return super()._action_replace_file(actor, project_id, path, old, new)
        except diagnostic.ToolRejection as exc:
            diagnostic.explain_replacement(self, actor, path, old, exc)
            raise

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        return router.dispatch(self, actor, project_id, tool, arguments, interface_profile)

    def _save_edit(self, actor, artifact, version, before, after, *, operation, paths):
        if (
            operation == "integrate"
            and before["files"] == after["files"]
            and before["entry_metadata"] == after["entry_metadata"]
        ):
            pid = after["included_patch_ids"][-1]
            # Bound products can carry real dependency provenance even with an empty diff.
            if not self._patch(pid).get("task_snapshots"):
                self.org_reject(
                    "This unbound patch adds no file changes. Keep the current version. "
                    "No integration or recheck is needed for this patch.",
                    "no_new_patch_content",
                    patch_id=pid,
                )
        if operation == "integrate":
            paths = sorted(
                k
                for k in before["files"].keys() | after["files"].keys()
                if any(
                    before[field].get(k) != after[field].get(k)
                    for field in ("files", "entry_metadata")
                )
            )
        result = super()._save_edit(
            actor, artifact, version, before, after, operation=operation, paths=paths
        )
        versions.record(self, actor, after, paths, result)
        return result

    def _action_recover_candidate(self, actor, project_id, current, version, mode):
        return versions.recover(self, actor, current, version, mode)

    def _action_resolve_conflict(self, actor, project_id, current, path, side):
        return versions.resolve(self, actor, current, path, side)

    def _event(self, actor, kind, **facts):
        if kind == "work_message" and facts.get("recipient"):
            event = dict(**facts, actor_id=actor, sequence=len(self.state["software_events"]) + 1)
            ref = self.org_current_identity(actor)["source_reference"]
            facts["receipt_binding"] = history.link(
                event, self.audit_state()["tests"].values(), ref
            )
        ev = super()._event(actor, kind, **facts)
        if kind == "work_message" and facts.get("recipient"):
            rt = self.handoff_runtime
            peer_history = dict(rt.roles[actor].get("peer_sequence", {}))
            if getattr(rt, "peer_signals", {}).get(actor):
                peer_history["first_peer_signal"] = True
            ref = self.org_current_identity(actor)["source_reference"]
            self.audit_state().setdefault("organization_findings", []).append(
                statement(ev, peer_history, ref)
            )
        return ev
