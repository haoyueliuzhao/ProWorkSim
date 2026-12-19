"""Use public organization patches with worker-specific source, scope and scheduling contracts."""

from copy import deepcopy

from . import software_osa_decision_v264 as incumbent
from . import software_osa_decision_v263 as writer
from . import software_organization_patch_v262 as graph
from .software_assignment_contract import VERSION, administrative, patch_refs, source_key
from .software_graph_execution_v230 import CALL_BOUND
from .software_graph_controller_v228 import PROJECT
from .software_fixed_organization_clone_v131 import clone_function
from .software_osa_reference_v255_5 import passages
from . import (
    software_work_scope,
    software_peer_findings,
    software_work_notices,
    software_work_test_evidence,
)

snapshot = graph.snapshot
PROMPT = (
    writer.PROMPT.replace(
        "product.receiver exactly matches the candidate consumer, ",
        "the controller fills the selected candidate's receiver, ",
    )
    + """ Optimize the actual missing user behavior at the project's public entrypoint. A green test is evidence only for the behavior and exact version it exercised. Prefer KEEP if the current owner can run the same discriminating check. Before CHANGE specify the missing observation relative to the owner's evidence, its producer, consumer and minimal reuse or verification step. Public diagnosis, counterexample and a resolved handoff count as products. Background events cannot prove new work. Inspect already assigned products and whether they were adopted before issuing a similar order. Use only the selected candidate's allowed first tools and accessible sources. Preserve the final signer's opportunity to test and submit."""
)
PROMPT += (
    " For public test failures compare the distinct errors, project locations, and original-tree results. "
    "Choose a discriminating public check at the user-facing entry before treating a narrow green selection as coverage. "
    " For a CHANGE pick one listed source and first tool from the same entry in that choice's first_steps. "
    "Package and requirement IDs describe work on the producer's workspace; use an accessible patch for peer review. "
    "A file-scoped package changes actual edit rights only for the named files. KEEP next_action and reevaluate go to the named worker."
    " An agreed requirement can still lack a runnable check. Separate public behavior from implementation choices. "
    "Consult open peer findings and same-selection baseline comparisons. A closed package must be reopened "
    "before editing; then test and pin the new version. A recipient has not acted merely because a message was delivered."
)


def capability(w, rt, actor):
    patches = patch_refs(w, actor)
    def scopes(patch):
        if hasattr(w, "can_retest"):
            from .software_repair_cycle import publication_tasks
            return publication_tasks(w, patch)
        return patch["task_snapshots"]

    artifact, version = w._object(actor, PROJECT, alias=actor)
    included = set(w._bundle(actor)[2]["included_patch_ids"]) if patches else set()
    current = w.org_current_identity(actor)
    return dict(
        workspace_tree=w._tree_hash(actor, current),
        workspace=source_key({"object_id": artifact["artifact_id"], "version_id": version}),
        patches=sorted(patches),
        published_versions={p: source_key(ref) for p, ref in patches.items()},
        own_patches=[p for p in patches if w._patch(p)["author"] == actor],
        review_grants_by_patch={
            pid: [
                t
                for t in scopes(w._patch(pid))
                if actor not in w.dynamic()["work"][t]["authors"]
            ]
            for pid in patches
            if w._artifact_current(w._patch(pid)) and w._patch(pid)["author"] != actor
        },
        review_patches=[
            p
            for p in patches
            if w._artifact_current(w._patch(p)) and getattr(w, "can_retest", w._review_scopes)(actor, w._patch(p))
        ],
        opened_reviews=[
            p
            for p, v in w.dynamic().get("review_views", {}).get(actor, {}).items()
            if p in patches
            and w._artifact_current(w._patch(p))
            and v["identity"] == w.org_patch_identity(p)
        ],
        incoming_patches=[
            p for p in patches if w._patch(p)["author"] != actor and p not in included
        ],
        native_tools=sorted(r["name"] for r in w._tool_definitions(PROJECT)),
        editable=w._editable_packages(actor),
    )


def review_grants(access, candidate):
    actor = candidate["producer"]
    tasks = {
        o["task"]
        for o in candidate["operations"]
        if o["operation"] == "VERIFY" and o["member"] == actor
    }
    return set(access["review_patches"]) | {
        p for p, scopes in access["review_grants_by_patch"].items() if tasks.intersection(scopes)
    }


def selections(state, c):
    refs, tools = incumbent.selections(state, c)
    actor = c["producer"]
    access = state["execution_access"].get(actor)
    if not access:
        # A JOIN may grant a fresh workspace and native tools on activation.
        if any(
            o["operation"] in {"JOIN", "RESUME"} and o["member"] == actor for o in c["operations"]
        ):
            return refs, sorted(
                set(tools)
                & {
                    "read_file",
                    "list_files",
                    "read_task",
                    "search_repository",
                    "locate_work",
                    "dynamic_status",
                    "send_message",
                }
            )
        return [], []
    tools = set(tools) & (set(access["native_tools"]) | {"staff_wait"})
    ops = c["operations"]
    has_owner = any(o["operation"] in {"OWNER", "SCOPE_WORK"} and o["member"] == actor for o in ops)
    owning = set(access["editable"]) & {o.get("task") for o in ops}
    if not owning and not has_owner:
        tools -= {"begin_work", "write_file", "replace_file", "fix_patch", "complete_work"}
    if not access["own_patches"]:
        tools.discard("handoff_patch")
    if not access["opened_reviews"]:
        tools.discard("run_patch_review_tests")
    if not access["incoming_patches"]:
        tools.discard("integrate_patch")
    if not review_grants(access, c):
        tools -= {"open_patch_review", "run_patch_review_tests"}
    return refs, sorted(tools)


def public_state(w, rt, evidence, arm):
    state = incumbent.public_state(w, rt, evidence, arm)
    if current := getattr(w, "coordination_candidates", ()):
        state["project_graph"]["coordination_candidates"] = deepcopy(current)
        state["decision_key"] = graph.sha([state["decision_key"], [r["id"] for r in current]])
    for key, c in list(state["candidates"].items()):
        ops = c["operations"]
        if (
            not ops
            or administrative(ops)
            or c["producer"] in state["organization_graph"]["priority"]
            or any(o["operation"] == "TURN" and o["member"] == c["producer"] for o in ops)
        ):
            continue
        # Preserve the proposed change, and actually schedule the member asked to deliver.
        # Family-specific controllers can decline a composite; the original graph is untouched.
        scheduled = [*ops, graph.op("TURN", member=c["producer"])]
        alternative = {
            **c,
            "operations": scheduled,
            "reserved_worker_actions": [o["member"] for o in scheduled if o["operation"] == "TURN"],
        }
        if "target_version" in c:
            alternative["target_version"] = state["organization_graph"]["version"] + len(scheduled)
        try:
            graph.validate(w, rt, arm, alternative)
        except (ValueError, KeyError):
            continue
        del state["candidates"][key]
        state["candidates"][graph.sha(scheduled)[:16]] = alternative
    state["decision_key"] = graph.sha([VERSION, state["decision_key"], sorted(state["candidates"])])
    actors = set(w.available_workers()) - set(rt.stopped) - set(rt.work_ended)
    state["execution_access"] = {m: capability(w, rt, m) for m in sorted(actors)}
    for req in state["project_graph"].get("organization_requests", []):
        if req.get("owner_confirmation_required"):
            req["scope_status"] = "Awaiting the owner's exact file confirmation."
        elif files := software_work_scope.file_request(w, req):
            worker, paths = files
            req["scope_status"] = (
                software_work_scope.scope_conflict(w, req["task"], worker, paths)
                or "Eligible for a file-scoped assignment."
            )
    quotes = getattr(w, "public_requirements", {})
    excerpts = [
        dict(
            source=ref,
            text=text[:320],
            requirements=[k for k, v in quotes.items() if text in v.replace("\r\n", "\n")],
        )
        for ref, text in passages(state).items()
    ]
    if excerpts:
        state["project_graph"]["public_expectations"] = excerpts[:8]
    trigger = state["project_graph"].get("trigger") or {}
    rid = trigger.get("request")
    channel = w.control().get("channel_requests", {}).get(rid)
    if channel and channel["status"] == "pending":
        message = w.audit_state().get("channel_request_bodies", {}).get(rid)
        if message is not None:
            state["project_graph"]["triggering_channel_message"] = dict(
                request=rid,
                tasks=channel["tasks"],
                sender=channel["sender"],
                recipient=channel["recipient"],
                content=message,
                delivered=False,
            )
    final = w.final_validation("member_001")
    if final.get("public_repair_evidence"):
        state["project_graph"]["public_repair_evidence"] = final["public_repair_evidence"]
    if final.get("repair_verification"):
        state["project_graph"]["repair_verification"] = final["repair_verification"]
    tests = list(w.audit_state()["tests"].values())
    state["project_graph"]["owner_next_steps"] = {
        a: software_work_notices.work_access(w, a) for a in sorted(actors)
    }
    state["project_graph"]["peer_findings"] = software_peer_findings.view(w)
    from . import software_work_lifecycle

    work = software_work_lifecycle.summarize(w, viewer="organization_strategy")
    state["project_graph"]["work_product_states"] = {
        t: dict(
            state=r["state"],
            milestones={k: v["event"] for k, v in r["milestones"].items()},
            open_blockers=r["open_blockers"],
        )
        for t, r in work.items()
    }
    state["project_graph"]["same_selection_checks"] = (
        software_work_test_evidence.baseline_comparisons(tests, final.get("tree_hash"))
    )
    if any(p["completion"] for p in w.dynamic()["work"].values()):
        ready = w._action_delivery_readiness("member_001", PROJECT)
        actionable = [route[0] for route in ready.get("review_routes", [])]
        if ready.get("explicit_submission_available"):
            actionable = ready["next_actions"]
        if actionable:
            state["project_graph"]["delivery_actions"] = [
                {
                    k: a[k]
                    for k in (
                        "actor",
                        "task_id",
                        "patch_id",
                        "tool",
                        "needs_channel",
                        "existing_test",
                        "test_passed",
                    )
                    if k in a
                }
                for a in actionable
            ]
    control = software_work_test_evidence.latest_test_file_control(tests, final.get("tree_hash"))
    if control:
        state["project_graph"]["changed_test_on_original_code"] = control
    state["project_graph"]["test_relevance"] = [
        dict(
            sequence=r["test_sequence"],
            by=r["worker_id"],
            selected=r["selection"],
            status=r["execution_status"],
            named_cases=r.get("executed_case_count"),
            selected_files=r.get("selected_files", [])[:8],
            behavior_evidence=r.get("behavior_evidence", "no_recorded_judgment"),
            representative_failures=r.get("named_failures", []),
            on_final_content=(
                bool(final.get("tree_hash")) and r["tree_hash"] == final["tree_hash"]
            ),
            verified_requirements=[
                c["requirement_id"]
                for c in r["requirement_claims"]
                if c.get("oracle_verified") and r["execution_status"] == "PASSED"
            ],
        )
        for r in tests[-6:]
    ]
    return state


def workspace_contains(access, final, source):
    ref = final.get("source_reference")
    return bool(
        source
        and (
            source == access.get("workspace")
            or ref
            and source == source_key(ref)
            and final.get("tree_hash")
            and access.get("workspace_tree") == final["tree_hash"]
        )
    )


def check_pair(state, c, src, tool):
    access = state["execution_access"].get(c["producer"], {})
    final = state["project_graph"].get("candidate_validation") or {}
    target = source_key(final["source_reference"]) if final.get("source_reference") else None
    exact_version = access.get("published_versions", {}).get(src, src)
    if src == final.get("tree_hash"):
        exact_version = target
    work = state["organization_graph"]["work"]
    abstract = set(work) | {r for t in work.values() for r in t["scope"]}
    if src not in abstract and tool in {
        "write_file",
        "replace_file",
        "begin_work",
        "complete_work",
        "fix_patch",
        "submit_integration",
    }:
        if not workspace_contains(access, final, exact_version):
            raise ValueError(
                "product: this action operates on the worker's own workspace; choose its current version or assigned package"
            )
    if (
        tool in {"open_patch_review", "run_patch_review_tests", "integrate_patch", "handoff_patch"}
        and src in abstract
    ):
        raise ValueError("product: select the accessible patch or version for this operation")
    if tool == "handoff_patch" and src not in access.get("own_patches", ()):
        raise ValueError("product: handoff requires the producer's own published patch ID")
    if src not in abstract and tool in {
        "read_file",
        "list_files",
        "locate_work",
        "search_repository",
        "run_tests",
        "open_patch_review",
        "run_patch_review_tests",
        "integrate_patch",
    }:
        if tool == "run_tests":
            if not workspace_contains(access, final, exact_version):
                raise ValueError(
                    "product: the producer's test workspace does not contain that exact source"
                )
        elif (
            exact_version != access.get("workspace")
            and exact_version not in access.get("published_versions", {}).values()
        ):
            raise ValueError(
                "product: the exact source is not readable; request a publication first"
            )
        if tool in {"open_patch_review", "run_patch_review_tests"}:
            review_versions = {access["published_versions"][p] for p in review_grants(access, c)}
            if exact_version not in review_versions:
                raise ValueError("product: the worker has no review grant on the selected version")
        if tool == "run_patch_review_tests" and exact_version not in {
            access["published_versions"][p] for p in access["opened_reviews"]
        }:
            raise ValueError("product: open this exact review candidate before testing it")
        if tool == "integrate_patch" and exact_version not in {
            access["published_versions"][p] for p in access["incoming_patches"]
        }:
            raise ValueError(
                "product: integration needs a readable peer candidate not yet included"
            )


def usable(state, c, plan):
    refs, tools = selections(state, c)
    if plan["first_tool"] not in tools or plan["source"] not in refs:
        raise ValueError(
            "product: choose a source and tool together from this candidate's first_steps"
        )
    check_pair(state, c, plan["source"], plan["first_tool"])
    if administrative(c["operations"]):
        return
    final = state["project_graph"].get("candidate_validation") or {}
    if (
        plan.get("kind") in {"validation", "counterexample"}
        and final.get("source_reference")
        and plan["source"]
        in {final.get("patch_id"), final.get("tree_hash"), source_key(final["source_reference"])}
    ):
        access = state["execution_access"].get(c["producer"], {})
        version = source_key(final["source_reference"])
        exact_workspace = workspace_contains(access, final, version)
        reviewable = (
            any(access["published_versions"][p] == version for p in review_grants(access, c))
            if access
            else False
        )
        if not exact_workspace and not reviewable:
            raise ValueError(
                "product: the producer cannot test this exact candidate. Choose an addressed review grant or request publication first."
            )
    ops = c["operations"]
    priority = state["organization_graph"]["priority"] + [
        o["member"] for o in ops if o["operation"] == "TURN"
    ]
    if c["producer"] not in priority:
        raise ValueError("product: no scheduled worker opportunity for this assignment")
    slots = len(priority) + int(
        not priority or priority[-1] != "member_001" or c["producer"] == "member_001"
    )
    budget = state["resources"]
    if (
        min(budget["remaining_attempts"], budget["remaining_decisions"]) < slots
        or budget["available_tokens"] < slots * CALL_BOUND
    ):
        raise ValueError(
            "cost: insufficient budget for queued turns and a subsequent signer opportunity"
        )


def checked(state, d):
    c = writer.checked(state, d)
    if c:
        usable(state, c, d["product"])
    return c


def packet(state):
    p = incumbent.packet(state)
    final = state["project_graph"].get("candidate_validation") or {}
    for actor, target in p["final_test_access_by_producer"].items():
        if target:
            access = state["execution_access"].get(actor, {})
            target["can_test_in_own_workspace"] = "run_tests" in access.get(
                "native_tools", ()
            ) and workspace_contains(access, final, target["version"])
    for field in (
        "peer_findings",
        "work_product_states",
        "owner_next_steps",
        "same_selection_checks",
        "delivery_actions",
        "changed_test_on_original_code",
        "repair_verification",
        "public_repair_evidence",
        "coordination_candidates",
    ):
        if state["project_graph"].get(field):
            p["project"][field] = state["project_graph"][field]
    p["project"]["test_relevance"] = state["project_graph"]["test_relevance"]
    if state["project_graph"].get("channel_requests"):
        p["project"]["channel_requests"] = state["project_graph"]["channel_requests"]
    if "triggering_channel_message" in state["project_graph"]:
        p["project"]["triggering_channel_message"] = state["project_graph"][
            "triggering_channel_message"
        ]
    if "public_expectations" in state["project_graph"]:
        p["project"]["public_expectations"] = state["project_graph"]["public_expectations"]
    for key, ch in p["choices"].items():
        c = state["candidates"][key]
        del ch["source_ids"], ch["possible_first_tools"]
        grouped = {}
        sources, tools = selections(state, c)
        for src in sources:
            allowed = []
            for tool in tools:
                try:
                    check_pair(state, c, src, tool)
                except ValueError:
                    continue
                allowed.append(tool)
            if allowed:
                grouped.setdefault(tuple(allowed), []).append(src)
        ch["first_steps"] = [
            dict(sources=refs, tools=list(names)) for names, refs in grouped.items()
        ]
        access = state["execution_access"].get(c["producer"], {})
        if access:
            ch["test_access"] = dict(
                own_workspace=access["workspace"],
                writable_packages=access["editable"],
                new_file_scopes=[
                    o["paths"] for o in c["operations"] if o["operation"] == "SCOPE_WORK"
                ],
                reviewable_patches=sorted(review_grants(access, c)),
            )
    return p


def schema(state):
    spec = incumbent.schema(state)
    product = spec["properties"]["product"]
    product["required"].remove("receiver")
    product["properties"]["receiver"] = {
        **product["properties"]["receiver"],
        "description": "Optional. Filled from the selected candidate.",
    }
    spec["allOf"] = [
        {
            "if": {"required": ["choice"], "properties": {"choice": {"enum": ["KEEP", "ABSTAIN"]}}},
            "then": {"not": {"anyOf": [{"required": ["product"]}, {"required": ["cost"]}]}},
            "else": {"required": ["product", "cost"]},
        }
    ]
    return spec


def bind_decision(state, decision):
    candidate = (
        state["candidates"].get(decision.get("choice"))
        if isinstance(decision.get("choice"), str)
        else None
    )
    if candidate and isinstance(decision.get("product"), dict):
        return {**decision, "product": {**decision["product"], "receiver": candidate["consumer"]}}
    return decision


def finding_field(field):
    if "." in field:
        return field.split(".", 1)[0]
    return "product" if field in ("receiver", "first_tool", "first_action") else field


def critic_wire(state, decision):
    fields = schema(state)["properties"]
    labels = list(fields) + ["receiver", "first_action", "first_tool"]
    labels.extend(
        parent + "." + item
        for parent, spec in fields.items()
        for item in spec.get("properties", {})
    )
    spec = writer.obj(
        {
            "verdict": {"enum": ["APPROVE", "REVISE"]},
            "findings": {
                "type": "array",
                "maxItems": 5,
                "items": writer.obj({"field": {"enum": labels}, "reason": writer.TEXT}),
            },
        }
    )
    spec["allOf"] = [
        {
            "if": {"properties": {"verdict": {"const": "APPROVE"}}},
            "then": {"properties": {"findings": {"maxItems": 0}}},
            "else": {"properties": {"findings": {"minItems": 1}}},
        }
    ]
    description = (
        writer.CRITIC
        + " Return APPROVE with an empty findings array when the plan is acceptable. Return REVISE only for "
        "actionable objections, with the exact field and correction needed. Judge newly granted scope and same-content test access using the offered first_steps. "
        "A check can be new evidence for a known requirement. A black-box check need not decide the implementation. "
        "A composed but undelivered message is unavailable to its recipient. Cite the concrete remaining risk."
    )
    return writer.request(description, {"state": packet(state), "decision": decision}, spec)


ctx = {
    **vars(writer),
    "PROMPT": PROMPT,
    "checked": checked,
    "packet": packet,
    "schema": schema,
}
_compile_choice = clone_function(writer.compile_choice, ctx)


def compile_choice(state, decision):
    return _compile_choice(state, bind_decision(state, decision))


wire = clone_function(writer.wire, ctx)
_repair_wire = clone_function(writer.repair_wire, ctx)


def repair_wire(state, draft, findings):
    request = _repair_wire(state, draft, findings)
    spec = request["tools"][0]["function"]["parameters"]
    spec["minProperties"] = 1
    props = spec["properties"]
    if draft and "choice" not in props:
        props["choice"] = {"const": "ABSTAIN"}
    return request


_assess = clone_function(
    writer.assess,
    {
        **ctx,
        "wire": wire,
        "compile_choice": compile_choice,
        "critic_wire": critic_wire,
        "repair_wire": repair_wire,
    },
)


def assess(state, ask):
    return _assess(state, ask, bind_decision=bind_decision, finding_field=finding_field)


def apply(w, rt, state, d):
    d = bind_decision(state, d)
    proposal = compile_choice(state, d)
    r = graph.activate(w, rt, {**state, "assignment_decision": d}, proposal)
    key = state["decision_key"]
    with w.store.lock():
        w.state = w.store.load()
        j = w.audit_state()["patch_journal"][key]
        if "decision" not in j:
            cutoff = r.get("assignment_cutoff", len(w.state["software_events"]))
            j.update(decision=deepcopy(d), after_sequence=cutoff, opportunity=rt.opportunities)
        if r["status"] == "CHANGE" and d.get("product"):
            from .software_assignment_contract import package_ids

            j["bound_packages"] = package_ids(j, w)
            j.setdefault("bound_epochs", {t: w.epoch(t) for t in j["bound_packages"]})
        if r["status"] == "KEEP" and "worker_advice" not in j:
            fv = state["project_graph"].get("candidate_validation") or {}
            j["worker_advice"] = dict(
                **d["current_path"],
                reevaluate=d["reevaluate"],
                source=fv.get("source_reference"),
                recent_tests=state["project_graph"]["test_relevance"][-2:],
            )
        request_id = (state["project_graph"].get("trigger") or {}).get("request")
        selected_requests = {o.get("request") for o in r.get("completed", [])} | {request_id}
        for req in state["project_graph"].get("organization_requests", []):
            row = w.audit_state()["requests"].get(req["id"])
            if (
                row
                and row["status"] == "pending"
                and req["id"] in selected_requests
                and r["status"] in {"CHANGE", "KEEP", "ABSTAIN"}
            ):
                row.update(
                    status="assessed", decision_key=key, choice=d["choice"], reason=d["comparison"]
                )
        for req in state["project_graph"].get("channel_requests", []):
            row = w.control().get("channel_requests", {}).get(req["id"])
            if (
                not row
                or req["id"] not in selected_requests
                or row["status"] != "pending"
                or row.get("content_id") != req.get("content_id")
            ):
                continue
            if all(w._work_link(t, row["sender"], row["recipient"]) for t in row["tasks"]):
                row["status"] = "granted"
            elif r["status"] in {"CHANGE", "KEEP", "ABSTAIN"}:
                row.update(
                    status="declined" if r["status"] == "KEEP" else "deferred",
                    reason=d["comparison"],
                    reevaluation=d["reevaluate"]["trigger"],
                )
        w.store.save(w.state)
    return r


def decision_provenance(trace, candidates):
    initial = trace[0].get("reply")
    choice = initial.get("choice") if isinstance(initial, dict) else None
    route = "unrecognized"
    if isinstance(choice, str):
        if choice in {"KEEP", "ABSTAIN"}:
            route = choice
        elif choice in candidates:
            route = "CHANGE"
    fallback = trace[-1]["phase"] == "controller_abstention"
    return dict(
        initial_choice=route,
        disposition_source="controller_fallback" if fallback else "model",
        fallback_stage=trace[-1].get("reason_stage") if fallback else None,
        fallback_findings=trace[-1].get("unresolved") if fallback else None,
    )
