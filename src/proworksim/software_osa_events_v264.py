"""Detect evidence changes that warrant a strategy opportunity. Ordinary work never forces CHANGE."""

from copy import deepcopy
from .software_organization_patch_v247 import sha
from . import software_evidence_v262 as contract
from . import software_coding_workflow as previous
from .software_public_test_history import root_pytest_nodes
from .software_public_actions import public_action
from .software_coordination_observer import CoordinationObserver, KNOWN_AUTHORITY

TESTS = {"run_tests", "run_patch_review_tests"}
EDITS = {"write_file", "replace_file", "create_file", "rename_file", "delete_file"}


def named_tests(result):
    from .software_failure_graph_v246 import failure_targets

    failed, passed = failure_targets(result)
    targets = {node: "passed" for node in passed}
    targets.update({node: "failed" for _, node in failed})
    targets.pop("model-selected-public-entrypoint", None)
    for group in result.get("directory", []):
        for row in group.get("entries", []):
            target = row.get("test_id")
            if (
                target
                and target not in {"model-selected-public-entrypoint", "public-repository-tests"}
                and row.get("status") in {"passed", "failed"}
            ):
                targets[target] = row["status"]
    return targets


class Events:
    def __init__(self):
        self.seen = set()
        self.test_history = {}
        self.last_progress = 0
        self.stall_window = 0
        self.repeated_inspections = {}
        self.last_event = None
        self.product_turns = {}
        self.product_progress = {}

    def unique(self, kind, identity, **facts):
        event_id = sha([kind, identity])
        if event_id in self.seen:
            return None
        self.seen.add(event_id)
        return dict(type=kind, id=event_id, **facts)

    def restore_public_comparisons(self, events):
        """Resume only attested comparison history. Historical observations do not trigger new decisions."""
        for e in events:
            if e.get("kind") != "test" or not e.get("executed"):
                continue
            ex = (e.get("public_execution") or {}).get("execution") or {}
            ref = e.get("source_reference")
            if not ref or not ex.get("command_executed") or ex.get("hidden_evaluator"):
                continue
            scope = e["actor_id"], ref["object_id"]
            previous_run = dict(
                source=deepcopy(ref),
                command=e.get("operation_id"),
                public_test_sequence=e["sequence"],
            )
            for node, status in root_pytest_nodes(e).items():
                self.test_history[(*scope, node)] = dict(previous_run, status=status)
            selected = e.get("public_test_selection") or {}
            if selected.get("targets") and (ex.get("counts") or {}).get("tests_run", 0) > 0:
                self.test_history[(*scope, "selection", sha(selected))] = dict(
                    previous_run, status="passed" if e["passed"] else "failed"
                )

    def observe(self, step, outcome, work=None):
        who = outcome.get("worker_id")
        d = outcome.get("decision") or {}
        r = outcome.get("response") or {}
        args = d.get("arguments") or {}
        tool = d.get("action")
        v = r.get("result") or {}
        if not isinstance(v, dict):
            v = {}
        command = r.get("command_id")
        if not command:
            return None
        ref = v.get("source_reference") or {}

        def event(kind, ident, **data):
            return self.unique(kind, ident, step=step, member=who, command=command, **data)

        active = (work or {}).get("unmet_order")
        if active and active.get("producer") == who and tool:
            if r.get("ok") and (
                tool in EDITS
                or tool == "integrate_patch"
                or v.get("executed")
                or v.get("handoff_sequence")
                or v.get("evidence_id")
            ):
                self.product_turns[active["key"]] = 0
                self.product_progress[active["key"]] = command
            else:
                self.product_turns[active["key"]] = self.product_turns.get(active["key"], 0) + 1
        if not r.get("ok"):
            error = r.get("error")
            rej = error.get("rejection") if isinstance(error, dict) else None
            if not isinstance(rej, dict):
                return None
            code = rej.get("code")
            if code == "open_public_failures":
                context = rej.get("context", {})
                return event(
                    "verification",
                    [
                        code,
                        context.get("source"),
                        (context.get("public_failure_summary") or {}).get("open_group_ids"),
                    ],
                    reason="Open public failures need targeted rechecking or a source-bound disposition.",
                    source=context.get("source"),
                    task=args.get("task_id"),
                )
            ready = rej.get("context", {}).get("readiness", {})
            gaps = [x for x in ready.get("gaps", []) if "upstream" in x.get("kind", "")]
            if (work or {}).get("observe_authority") and (
                code in {"file_scope_reserved", "outside_file_scope", "unavailable_file_scope"}
                or code == "dynamic_owner_required" and tool not in KNOWN_AUTHORITY
                or tool == "fix_patch" and code == "dynamic_patch_scope_required" and not work.get("owned_packages")
            ):
                task = (rej.get("context") or {}).get("task_id") or args.get("task_id") or (args.get("task_ids") or [None])[0] or work.get("task")
                return event("workload", ["authority", who, task, work.get("graph_version")], task=task,
                             reason=code, source=work.get("source"))
            if gaps or code in {
                "dynamic_dependency_not_ready",
                "structural_merge_conflict",
                "unresolved_integration_conflict",
            }:
                typ = (
                    "dependency"
                    if gaps or code == "dynamic_dependency_not_ready"
                    else "integration"
                )
                return event(
                    typ,
                    [who, args.get("task_id"), code, gaps, (work or {}).get("source")],
                    task=args.get("task_id"),
                    reason=code,
                    gaps=gaps,
                    source=(work or {}).get("source"),
                )
            if tool == "submit_integration" and code in {
                "work_test_missing",
                "work_test_stale",
                "work_test_failed",
                "final_test_required",
            }:
                return event(
                    "verification",
                    [who, (work or {}).get("source"), code],
                    reason=code,
                    source=(work or {}).get("source"),
                )
            return None
        # Preserve the existing idle-member workload signal, distinct from a prerequisite alert.
        if (tool in {"work_readiness","dynamic_status"} and v.get("ready") is False
                and (work or {}).get("observe_authority") and work.get("owned_packages") == []
                and any(isinstance(g,dict) and g.get("kind") == "not_owner" for g in v.get("gaps", []))):
            return event("workload", ["authority", who, args.get("task_id"), work.get("graph_version")],
                         task=args.get("task_id"), owner=v.get("owner"), reason="requested work belongs to another member")
        if tool == "integrate_patch" and v.get("conflict_count", 0) > 0:
            return event(
                "integration",
                [who, v.get("patch_id"), ref],
                patch=v.get("patch_id"),
                source=ref,
                conflicts=v.get("conflicts", []),
            )
        if v.get("strategy_request") or v.get("channel_request"):
            req = v.get("strategy_request") or v["channel_request"]
            if req.get("status") == "pending":
                scopes = req.get("tasks") or ([req["task"]] if req.get("task") else [])
                return event(
                    "workload",
                    [req["id"], req.get("version"), req.get("content_id"), req.get("request_basis"), req.get("confirmation_sequence")],
                    request=req["id"],
                    task=scopes[0] if len(scopes) == 1 else None,
                    tasks=scopes,
                    reason="pending channel, message not delivered" if v.get("channel_request") else "addressed worker request",
                )
        if tool in TESTS and v.get("executed") and ref:
            fired = []
            nodes = {**named_tests(v), **(work or {}).get("executed_public_nodes", {})}
            for target, status in nodes.items():
                scope = (who, ref.get("object_id"), target)
                prior = self.test_history.get(scope)
                if prior and prior["source"] != ref and status == "failed":
                    kind = "failure" if prior["status"] == "failed" else "regression"
                    change = event(
                        kind,
                        [scope, prior["source"], ref],
                        target=target,
                        previous=prior,
                        source=ref,
                        task=(work or {}).get("task"),
                    )
                    if change:
                        fired.append(change)
                self.test_history[scope] = dict(
                    status=status, source=deepcopy(ref), command=command, step=step
                )
            sel = (v.get("selection_normalization") or {}).get("executed") or args.get("selection")
            if (
                sel
                and sel.get("targets")
                and v.get("command_executed", True)
                and ((v.get("counts") or {}).get("tests_run") or 0) > 0
            ):
                scope = (who, ref.get("object_id"), "selection", sha(sel))
                prev = self.test_history.get(scope)
                if (
                    prev
                    and prev["status"] == "passed"
                    and prev["source"] != ref
                    and v.get("passed") is False
                ):
                    item = event(
                        "regression",
                        [scope, prev["source"], ref],
                        target=sel,
                        previous=prev,
                        source=ref,
                        reason="Same selected public test command changed from pass to fail; node-level history is not inferred",
                    )
                    if item:
                        fired.append(item)
                self.test_history[scope] = dict(
                    status="passed" if v.get("passed") else "failed",
                    source=deepcopy(ref),
                    command=command,
                    step=step,
                )
            receipt = v.get("versioned_test") or {}
            findings = (receipt.get("public_failure_summary") or {}).get("groups", [])
            actionable = [g for g in findings or [] if isinstance(g, dict) and g.get("classification")
                          and g["classification"] != "also_on_baseline" and (g.get("node") or g.get("report_id"))]
            if actionable and receipt.get("tree_hash") and receipt.get("test_sequence") and not receipt.get("on_baseline_content"):
                primary = next((g for g in actionable if g.get("node")), actionable[0])
                selection_only = not primary.get("node")
                target = (
                    dict(selection=receipt.get("selection"), report_id=primary.get("report_id"))
                    if selection_only
                    else dict(target=primary["node"])
                )
                typ = "regression" if primary["classification"] == "regression" else "verification"
                observed = event(
                    typ,
                    [
                        "incomplete-public-selection"
                        if selection_only
                        else "observed-public-errors",
                        receipt["tree_hash"],
                        [
                            (
                                g["classification"],
                                g.get("exception"),
                                g.get("project_site"),
                                g.get("selection_receipt_marker"),
                            )
                            if selection_only
                            else (g["classification"], g.get("exception"), g.get("project_site"))
                            for g in actionable
                        ],
                    ],
                    **target,
                    source=ref,
                    task=(work or {}).get("task"),
                    test_sequence=receipt["test_sequence"],
                    reason=(
                        "The public selection returned incomplete case evidence; inspect its report and selection."
                        if selection_only
                        else "Public failures on changed code; inspect error groups and original-tree evidence."
                    ),
                )
                if observed:
                    self.last_progress = step
                    return observed
            proof = v.get("repair_verification") or {}
            if proof.get("status") == "open" and proof.get("paired_runs") and not fired:
                unresolved = event(
                    "verification",
                    ["repair-contrast", proof["objective"], proof["tree"], proof["observed"]],
                    source=ref,
                    task=(work or {}).get("task"),
                    test_sequence=receipt.get("test_sequence"),
                    reason="The public comparison has not yet distinguished the issue input from a working control on this version.",
                )
                if unresolved:
                    return unresolved
            ordinary = v.get("public_repair_evidence") or {}
            if not proof and ordinary.get("status") == "regression_only" and not fired:
                gap = event(
                    "verification",
                    ["same-result-on-both-products", ordinary["tree"]],
                    source=ref,
                    task=(work or {}).get("task"),
                    test_sequence=receipt.get("test_sequence"),
                    reason="The team's changed public checks pass on the original and candidate. Check the issue entry and a different observable if repair evidence is needed.",
                )
                if gap:
                    return gap
            if fired:
                self.last_progress = step
                # One model opportunity per public execution, including a new regression when
                # the same run also reconfirms an existing failure.
                return next((t for t in fired if t["type"] == "regression"), fired[0])
        if tool == "fix_patch" and v.get("patch_id") and work and work.get("needs_validation"):
            return event(
                "verification",
                [v["patch_id"], ref],
                patch=v["patch_id"],
                source=ref,
                reason="published candidate is missing applicable verification",
            )
        if tool == "submit_integration" and v.get("submitted") is False and work:
            return event(
                "delivery",
                [work.get("source"), v.get("package_chain", {}).get("packages")],
                source=work.get("source"),
                reason="explicit closeout returned unresolved package obligations",
            )
        if (
            tool in EDITS
            or tool in TESTS
            and v.get("executed")
            or v.get("handoff_sequence")
            or v.get("evidence_id")
            or tool == "integrate_patch"
        ):
            self.last_progress = step
            self.stall_window = 0
            self.repeated_inspections.clear()
        if ((work or {}).get("observe_authority") and not work.get("owned_packages")
                and tool in {"read_file", "search_file", "search_repository"} and (ref or work.get("source"))):
            fingerprint = sha([who, tool, args, ref or work["source"], work["graph_version"]])
            visits = self.repeated_inspections.setdefault(fingerprint, set())
            visits.add(command)
            if len(visits) == 3:
                return event("stalled", ["repeated_inspection", fingerprint, self.last_progress],
                             task=work.get("task"), source=ref or work["source"],
                             inspections=sorted(visits), reason="A member without editable work repeated the same inspection three times on unchanged evidence.")
        if not active:
            return None
        key = active["key"]
        producer = active.get("producer")
        if producer:
            if who != producer or self.product_turns.get(key, 0) < 6:
                return None
            # A peer's edits can change the candidate many times during the same wait.
            identity = [key, producer, self.product_progress.get(key)]
        else:
            if step - max(self.last_progress, active["step"]) < 6 or self.stall_window == key:
                return None
            self.stall_window = key
            identity = [key, active.get("source")]
        return event(
            "stalled",
            identity,
            order=key,
            producer=producer,
            producer_turns=self.product_turns.get(key),
            reason="named product did not arrive in its six-opportunity window",
        )


def trigger_from_snapshot(state, cls, evidence):
    """Called only with observations attested at the exact branch cut."""
    return {"type": cls, "id": sha([cls, evidence]), **evidence}


class Observer(previous.Observer):
    account_prefix_strategy = True

    def __init__(self, checkpoint, condition, mode):
        super().__init__(checkpoint, condition, 6)
        self.mode = mode
        self.gate = Events()
        self.coordination = CoordinationObserver()
        self.assessed = set()
        self.first = None

    def attach(self, w, rt, task, out, signals, public_task):
        super().attach(w, rt, task, out, signals, public_task)
        contract.configure_risks(w, task)
        self.out = out

    def fold(self, t):
        if (
            not t
            or self.mode == "K"
            or self.mode == "O1"
            and self.first is not None
            or t["id"] in self.assessed
        ):
            return {}
        return {"coverage": self.envelope(t["type"]), "trigger": t, "event_id": t["id"]}

    def resume(self, facts):
        if self.checkpoint:
            from .software_sdk_resume_v203_3_4 import read
            control = read(self.checkpoint)[0]["control_state"]
            saved = control.get("coordination_observer")
            if saved:
                self.coordination = CoordinationObserver.restore(saved)
                self.w.coordination_candidates = self.coordination.current()
            self.w.last_public_refusal = control.get("last_public_refusal")
        self.gate.restore_public_comparisons(self.w.state["software_events"])
        for m in self.rt.members:
            self.rt.policies[m].conversation.send_message(
                "Resume the public task in your own workspace. Inspect dynamic_status for your work and the final verification target."
            )
        self.gate.last_progress = self.rt.opportunities
        initial = facts.get("trigger")
        if initial:
            self.gate.seen.add(initial["id"])
        return self.fold(initial if initial and initial["type"] != "normal" else None)

    def checkpoint_state(self, facts):
        return {**super().checkpoint_state(facts), "coordination_observer": self.coordination.checkpoint(),
                "last_public_refusal": getattr(self.w, "last_public_refusal", None)}

    def observe_coordination(self, outcome):
        event = public_action(outcome, self.rt.opportunities)
        if (event["status"] == "refused" and event["step"] > self.coordination.step
                and event.get("command_id", event["id"]) not in self.coordination.commands):
            # Record even an isolated or unclassified refusal; logging a receipt does not call OSA.
            receipt = {k: event[k] for k in (
                "id", "step", "command_id", "actor", "tool", "status", "error", "error_source",
                "exception_family", "rejection_category", "task_id", "patch_id", "owner", "reviewer",
                "peer", "recipient", "to_member", "work_epoch", "organization_version", "gaps") if k in event}
            self.w.last_public_refusal = receipt
            self.record("ADA_TOOL_REFUSED", receipt=receipt)
        transitions = self.coordination.observe(event)
        self.w.coordination_candidates = self.coordination.current()
        for change in transitions:
            self.record("ADA_COORDINATION", observation=change)
        return next((r for r in transitions if r["status"] == "candidate"), None)

    def observe(self, outcome, facts):
        self.track_product(outcome)
        update_products(self.w, outcome)
        self.last_qualified = None
        w = self.w
        coordination = self.observe_coordination(outcome)
        if w.protocol()["terminal"]:
            return {}
        self.progress.observe(self.rt.opportunities, outcome)
        d = w.audit_state()["patch_journal"]
        job = next(
            ((k, v) for k, v in reversed(d.items()) if v["status"] == "CHANGE" and "decision" in v),
            None,
        )
        view = w.final_validation("member_001")
        source = outcome.get("worker_id")
        work = {
            "source": view["source_reference"],
            "task": w.dynamic()["active_work"].get(source),
            "needs_validation": not bool(view["exact_final_test"]),
        }
        if hasattr(w, "file_scope_offers"):
            owned = [t for t, row in w.dynamic()["work"].items()
                     if not row["children"] and not row["completion"] and w._task(t)["owner"] == source]
            leaves = [t for t, row in w.dynamic()["work"].items() if not row["children"] and not row["completion"]]
            work.update(observe_authority=True, owned_packages=owned, graph_version=w.control()["version"])
            if not work["task"] and len(leaves) == 1:
                work["task"] = leaves[0]
        if (outcome.get("decision") or {}).get("action") in TESTS:
            result = (outcome.get("response") or {}).get("result") or {}
            seq = (result.get("versioned_test") or {}).get("test_sequence")
            if seq is not None:
                event = next(
                    (
                        e
                        for e in reversed(w.state["software_events"])
                        if e["sequence"] == seq and e["actor_id"] == source
                    ),
                    {},
                )
                work["executed_public_nodes"] = root_pytest_nodes(event)
        if job and not job[1].get("fulfillment", {}).get("formed"):
            work["unmet_order"] = {
                "key": job[0],
                "step": job[1]["opportunity"],
                "source": view["source_reference"],
                "producer": job[1].get("expected",{}).get("producer"),
            }
        event = self.gate.observe(self.rt.opportunities, outcome, work)
        if not event and coordination:
            event = dict(type="workload", id=coordination["id"], step=coordination["step"],
                         member=coordination["member"], reason=coordination["pattern"],
                         scope=coordination["scope"], observed=coordination["observed"])
        self.last_qualified = event
        if event:
            self.record("V264_QUALIFIED_EVENT", event=event, policy=self.mode)
        return self.fold(event)

    def feedback(self, facts, receipt, proposal):
        trig = facts.get("trigger")
        if trig and self.mode == "O1":
            # A dispatched one-shot decision consumes its opportunity even if activation was rejected.
            self.first = self.first or trig["id"]
        if trig and receipt["status"] in {"KEEP", "CHANGE", "ABSTAIN"}:
            self.assessed.add(trig["id"])
            self.first = self.first or trig["id"]
            self.record(
                "V264_ASSESSED",
                event=trig["id"],
                decision=receipt["status"],
                opportunity=self.rt.opportunities,
            )


def update_products(world, outcome):
    """Join real public artifacts to the active order. A common test pass does not certify behavior."""
    r = outcome.get("response") or {}
    if not r.get("ok"):
        return
    v = r.get("result") or {}
    d = outcome.get("decision") or {}
    tool = d.get("action")
    a = d.get("arguments") or {}
    if tool not in {
        "fix_patch",
        "handoff_patch",
        "integrate_patch",
        "run_tests",
        "run_patch_review_tests",
        "org_review_patch",
    }:
        return
    with world.store.lock():
        world.state = world.store.load()
        j = world.audit_state()["patch_journal"]
        actor = outcome["worker_id"]
        changed = False
        for key, entry in reversed(j.items()):
            if entry.get("status") != "CHANGE" or not entry.get("decision"):
                continue
            plan = entry["decision"].get("product") or {}
            kind = plan.get("kind")
            producer = entry["expected"]["producer"]
            consumer = entry["expected"]["consumer"]
            scopes = {o["task"] for o in entry["patch"]["operations"] if "task" in o}
            record = entry.get("fulfillment", {})
            pid = v.get("patch_id") or a.get("patch_id")
            if pid and pid in world._software()["patches"]:
                p = world._patch(pid)
                if not scopes.intersection(p["task_snapshots"]):
                    continue
            else:
                p = None
            if (
                tool == "fix_patch"
                and p
                and actor == producer
                and kind == "code"
                and not record.get("formed")
            ):
                record.update(
                    formed=True,
                    patch_id=pid,
                    source_reference=p["source_reference"],
                    command=r["command_id"],
                    validated=False,
                )
            elif (
                tool == "integrate_patch"
                and p
                and actor == producer
                and kind == "integration"
                and v.get("conflict_count") == 0
                and any(
                    o.get("patch") == pid or o.get("role") == "integrate:" + pid
                    for o in entry["patch"]["operations"]
                )
            ):
                record.update(
                    formed=True,
                    patch_id=pid,
                    source_reference=v.get("source_reference"),
                    command=r["command_id"],
                    validated=False,
                )
            elif (
                record.get("patch_id")
                and pid == record["patch_id"]
                and tool == "handoff_patch"
                and actor == producer
                and v.get("recipient") == consumer
                and v.get("handoff_sequence")
            ):
                record["delivered"] = v["handoff_sequence"]
            elif (
                record.get("patch_id")
                and pid == record["patch_id"]
                and tool == "integrate_patch"
                and actor == consumer
                and v.get("conflict_count") == 0
            ):
                record["adopted"] = True
                record["adoption_command"] = r["command_id"]
            elif (
                tool in TESTS
                and kind == "integration"
                and record.get("formed")
                and v.get("versioned_test")
                and v["versioned_test"]["source_reference"] == record.get("source_reference")
                and v["versioned_test"]["execution_status"] == "PASSED"
            ):
                record.update(
                    mechanical_integration_verified=True,
                    verification_sequence=v["versioned_test"]["test_sequence"],
                )
            else:
                continue
            entry["fulfillment"] = record
            changed = True
            break
        if changed:
            world.store.save(world.state)
