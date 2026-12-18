"""One checked dispatch boundary for the coding team. No simulated management actions."""

from copy import deepcopy
import ast

from . import software_coding_surface as surface
from . import software_worker_feedback as feedback
from . import software_assignment_contract as contract
from . import software_work_scope as scope
from . import software_candidate_finish as finish
from .software_context_builder_v230 import identity
from .software_team_v321 import LOOKUPS
from .software_team_v322 import test_hint
from .software_team_v328_3 import empty_guard
from .software_workflow_v261 import VIEWS
from .world_core import WorldCore
from .tool_outcomes import ToolRejection

TESTS = {"run_tests", "run_patch_review_tests"}
READS = LOOKUPS | {"diff_workspace", "locate_work", "read_task"}
CURSOR_ERRORS = {
    "Cursor belongs to another operation or source version",
    "Cursor is outside the saved content",
    "Search cursor belongs to another member, query or source version",
}


def report_blocker(w, actor, args):
    """Separate admission of a public fact from authorization of an optional file grant."""
    if not w.has_osa:
        w.org_reject("This team has no OSA.", "fixed_team_no_osa")
    if not args["blocker"].strip():
        w.org_reject("Describe the work gap.", "empty_request")
    work = w.dynamic()["work"]
    requested = args.get("task_id")
    task = requested if requested in work else "work_root"
    version = w.control()["version"]
    key = identity([actor, version, task, w.epoch(task), args])[:20]
    store = w.audit_state()["requests"]
    if key not in store:
        detail = dict(
            blocker=args["blocker"],
            needed_change=args.get("needed_change") or "Assess the reported blocker",
            expected_product=args.get("expected_product")
            or "An actionable assignment or a decision to keep the current team",
            explicit_scope_only=True,
        )
        if requested and requested != task:
            detail["scope_status"] = "Unrecognized work package. Report retained for the team."
        if grant := args.get("file_scope"):
            worker = grant["worker"]
            rt = w.handoff_runtime
            if worker not in (set(w.available_workers()) - set(rt.stopped) - set(rt.work_ended)):
                issue = "Select an active worker."
            else:
                issue = scope.scope_conflict(w, task, worker, grant["paths"])
            if issue:
                detail["scope_status"] = issue
            else:
                detail["file_scope"] = deepcopy(grant)
        event = w._event_dynamic(
            actor, "organization_request", task_id=task, request_id=key, **detail
        )
        store[key] = dict(
            id=key,
            task=task,
            sender=actor,
            version=version,
            status="pending",
            event_sequence=event["sequence"],
            **detail,
        )
    return dict(strategy_request=deepcopy(store[key]), organization_changed=False)


def prepare_edit(w, actor, tool, args):
    raw = w.dynamic()
    eligible = w._editable_packages(actor)
    task = raw["active_work"].get(actor)
    if not task and len(eligible) == 1:
        task = eligible[0]
    if task not in eligible:
        w.org_reject(
            "Select an editable package. Check current dependencies.",
            "dynamic_work_context_required",
            eligible_packages=eligible,
        )
    scope.check_edit(w, actor, tool, args)
    if not raw["active_work"].get(actor):
        w._action_begin_work(actor, contract.PROJECT, task)
    return task


def post_test(w, actor, tool, args, result, before):
    if tool in TESTS and result.get("executed"):
        event = next(
            (
                e
                for e in reversed(w.state["software_events"][before:])
                if e["kind"] == "test"
                and e["actor_id"] == actor
                and e.get("source_reference")
                and e["source_reference"] == result.get("source_reference")
            ),
            None,
        )
        if event is None:
            result["case_status"] = "MISSING_CURRENT_RECEIPT"
            return
        result["test_receipt"] = dict(
            test_sequence=event["sequence"],
            source_reference=event["source_reference"],
            paths=w._test_paths(actor, event)[:30],
        )
        row = w.test_receipt(event, args.get("patch_id"), result)
        result.update(
            versioned_test=deepcopy(row),
            case_status=row["diagnostic"]["state"],
            public_diagnostic=row["diagnostic"],
            matches_delivery_candidate=contract.core.same_source(
                row, w.org_current_identity(finish.SIGNER)
            ),
            next_verification_target=w.final_validation(actor),
        )
    if result.get("report_id"):
        report = w._software()["test_reports"][result["report_id"]]
        seq = report["event_identity"]["test_event_sequence"]
        row = w.audit_state()["tests"].get(str(seq), {})
        if guidance := contract.regressions.public_test_design_feedback(row):
            result["public_check_on_two_versions"] = guidance
        if tool in TESTS and row:
            if proof := contract.repair.public_assessment(
                w.audit_state()["tests"].values(), row["tree_hash"]
            ):
                result["public_repair_evidence"] = proof
        if row.get("public_failure_summary"):
            result["diagnostic_summary"] = contract.regressions.owner_feedback(
                report, row["public_failure_summary"]
            )


def parse_warnings(files, paths):
    """Bounded host-parser hint only. Never execute code or infer runtime compatibility."""
    hints = []
    for path in paths[:12]:
        text = files.get(path)
        if not path.endswith(".py") or not isinstance(text, str) or len(text) > 262144:
            continue
        try:
            ast.parse(text)
        except SyntaxError as exc:
            hints.append(dict(path=path, line=exc.lineno, column=exc.offset, problem=exc.msg[:180]))
        except (ValueError, RecursionError, OverflowError):
            continue
    return hints


def lookup(w, actor, tool, args, result):
    ref = result.get("source_reference")
    if ref and tool in ("diff_workspace", "read_file") and result.get("next_cursor"):
        tail = result.get("text", "").rstrip().splitlines()
        if tail and len(tail[-1].strip()) >= 8:
            ends = w.pages.setdefault((actor, identity(ref)), [])
            ends.append(tail[-1].lstrip("+-")[-64:])
            del ends[:-16]
        result["partial_view"] = "More content exists. This page is not a replacement file."
    if ref and tool in LOOKUPS:
        seen = w.queries.setdefault(actor, {})
        stamp = identity([ref, tool, args])
        count = seen[stamp] = seen.get(stamp, 0) + 1
        if count > 1:
            result["repeated_lookup"] = dict(
                count=count,
                source=ref,
                matches=result.get("total_matches"),
                advice="Same source and arguments. Reuse the result or advance the cursor.",
            )
            w.last_repeat[actor] = result["repeated_lookup"]


def dispatch(w, actor, project, tool, arguments, interface_profile=None):
    """Use the existing source store and immutable handlers once per scheduled action."""
    if project != contract.PROJECT or tool not in surface.worker_tools(w.has_osa):
        w.org_reject("Use an enabled coding tool.", "tool_not_enabled")
    if tool == finish.TOOL and w.protocol()["terminal"] == "DELIVERED":
        return finish.World._tool_project_action(
            w, actor, project, tool, arguments, interface_profile
        )
    w._guard(actor, project)
    w._validate_arguments(tool, arguments)
    pending = getattr(w, "pending_inspections", {}).pop(actor, None)
    args = surface.normalize(w, actor, tool, arguments)
    w.last_repeat.pop(actor, None)
    if tool == surface.REQUEST:
        return report_blocker(w, actor, args)
    if tool in {"fix_patch", finish.TOOL} and (paths := w._conflicts(actor)):
        w.org_reject(
            "Resolve the recorded merge markers before publishing or signing.",
            "unresolved_integration_conflict",
            paths=paths[:10],
            count=len(paths),
        )
    if tool == finish.TOOL:
        if actor == finish.SIGNER:
            rt = w.handoff_runtime
            info = w.candidate_summary(actor)
            if not info["changed_paths"] and empty_guard(
                rt.team_budget.snapshot(),
                rt.roles[actor].get("confirm_empty") == info["source_reference"],
            ):
                w.org_reject(
                    "Empty workspace. Repeat only to explicitly end without a repair.",
                    "empty_candidate_confirmation",
                    source_reference=info["source_reference"],
                )
        return finish.World._tool_project_action(w, actor, project, tool, args, interface_profile)
    if tool == "send_message":
        peer = args["recipient"]
        rt = w.handoff_runtime
        if peer == actor or peer not in set(w.available_workers()) - set(rt.stopped) - set(
            rt.work_ended
        ):
            w.org_reject("Select a different available recipient.", "recipient_unavailable")
        w._edge(actor, peer)
        if args["task_id"] != "root_goal" and not w._message_link(args["task_id"], actor, peer):
            return w._request_link(actor, tool, args)
    if tool in READS and "patch_id" in args:
        visible = contract.patch_refs(w, actor)
        if args["patch_id"] not in visible:
            w.org_reject(
                "Choose an accessible patch or omit patch_id.",
                "inaccessible_source",
                published_patch_ids=sorted(visible),
            )
    if tool == "fix_patch":
        if not args["task_ids"] and not w.allow_unbound_publication:
            w.org_reject("Select an owned work package.", "dynamic_patch_scope_required")
        for task in args["task_ids"]:
            w._owned_leaf(actor, task, allow_complete=True)
    if tool == "read_file":
        args = feedback.page_request(args)
    if tool == "record_public_check":
        if args.get("requirement_id") not in w.dynamic()["requirements"]:
            w.org_reject("Choose a public requirement.", "unknown_public_requirement")
        args = w._check_arguments(actor, args)
    if tool == "dynamic_status":
        view = args.get("view", "package" if "task_id" in args else "current")
        if (view == "package") != ("task_id" in args) or (
            view != "organization" and {"limit", "after_sequence"} & args.keys()
        ):
            w.org_reject(
                "Use task_id only for the package view and paging only for organization.",
                "status_view_arguments",
            )
        args = {k: v for k, v in args.items() if k != "view"}
        target = VIEWS[view]
    else:
        target = tool
    adopted = None
    if tool == "complete_work" and not args.get("patch_id"):
        task = args["task_id"]
        adopted = w._completed_file_contributions(actor, task)
        if actor not in w._owned_leaf(actor, task)["authors"] and not adopted:
            w.org_reject("Provide evidence for non-code work.", "code_authorship_required")
        w._fresh_test(actor, w.org_current_identity(actor), [task], must_pass=True)
        args = dict(args, patch_id=w._fixed_for(actor, [task], "Complete tested authored work"))
    if tool in scope.EDIT_TOOLS:
        task = prepare_edit(w, actor, tool, args)
    if tool == "write_file":
        args = dict(args)
        w.confirmation = args.pop("confirm_overwrite", None)
    before = len(w.state["software_events"])
    try:
        result = WorldCore._tool_project_action(w, actor, project, target, args, interface_profile)
    except ToolRejection as exc:
        if (
            tool == "read_file"
            and args.get("patch_id")
            and exc.rejection["code"] == "source_path_not_found"
        ):
            recovery = exc.rejection.get("context", {}).get("recovery", {}).get("arguments")
            if recovery is not None:
                recovery["patch_id"] = args["patch_id"]
        if exc.rejection["code"] == "public_test_selection_invalid":
            hint = test_hint(w, actor)
            hint.pop("format_example_only", None)
            if hint and tool == "run_tests" and not args.get("evidence_id"):
                hint["suggestions"] = feedback.target_candidates(
                    w.public_test_entry,
                    w._bundle(actor)[2],
                    args.get("selection"),
                    w.candidate_summary(actor)["changed_paths"],
                )
            w.org_reject(
                str(exc) + " Select an accessible public test. Nothing ran.",
                "public_test_selection_invalid",
                public_entry=hint,
                executed=False,
            )
        if exc.rejection["code"] == "structural_merge_conflict":
            w.org_reject(
                "No files changed. Compare both versions and reconcile the differences explicitly.",
                "structural_merge_conflict",
                patch_id=args.get("patch_id"),
            )
        raise
    except ValueError as exc:
        if tool in READS and str(exc) in CURSOR_ERRORS:
            w.org_reject(
                "Restart without cursor, then use next_cursor on the same version.",
                "source_cursor_invalid",
                recovery=dict(
                    tool=tool, arguments={k: v for k, v in args.items() if k != "cursor"}
                ),
            )
        raise
    finally:
        if tool == "write_file":
            w.confirmation = None
    if tool == "complete_work" and not arguments.get("patch_id") and adopted:
        w.dynamic()["work"][args["task_id"]]["completion"]["integrated_file_contributions"] = (
            adopted
        )
        result["integrated_file_contributions"] = adopted
    if tool in scope.EDIT_TOOLS:
        authors = w.dynamic()["work"][task]["authors"]
        if actor not in authors:
            authors.append(actor)
        w._event_dynamic(
            actor,
            "work_performed",
            task_id=task,
            tool=tool,
            source_reference=w.org_current_identity(actor)["source_reference"],
        )
    if tool in scope.EDIT_TOOLS or tool == "integrate_patch":
        contract.findings.changed_version(w, actor)
        paths = result.get("paths") or result.get("changed_paths") or []
        if paths and (issues := parse_warnings(w._bundle(actor)[2]["files"], paths)):
            result["syntax_warning"] = dict(
                issues=issues,
                basis="Local Python parser only. Check target interpreter. No tests executed.",
            )
    if tool == "integrate_patch" and result.get("conflict_count"):
        result["repair_instructions"] = (
            "Resolve recorded merge markers and check the resulting version."
        )
    if tool == "send_message" and result.get("message_sequence"):
        ev = w.state["software_events"][result["message_sequence"] - 1]
        result["receipt_binding"] = ev.get("receipt_binding")
        contract.findings.record(w, actor, args, result)
    if tool in TESTS or tool == "read_test_result":
        post_test(w, actor, tool, args, result, before)
    if tool in READS:
        lookup(w, actor, tool, args, result)
    if tool == "read_file":
        feedback.page_notice(arguments, result)
    if pending and pending["selected"] == dict(tool=tool, arguments=arguments):
        result["inspection_turn"] = dict(executed=tool, deferred=pending["deferred"])
    w._assert_responsibility()
    return surface.status_view(result, arguments) if tool == "dynamic_status" else result
