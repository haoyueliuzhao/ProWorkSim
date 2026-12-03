"""Use public organization patches with worker-specific source, scope and scheduling contracts."""

from copy import deepcopy

from . import software_osa_decision_v264 as incumbent
from . import software_osa_decision_v263 as writer
from . import software_organization_patch_v262 as graph
from .software_assignment_contract import administrative, patch_refs, source_key
from .software_graph_execution_v230 import CALL_BOUND
from .software_graph_controller_v228 import PROJECT
from .software_fixed_organization_clone_v131 import clone_function

snapshot = graph.snapshot
PROMPT = (
    incumbent.ctx["PROMPT"]
    + """ Optimize the actual missing user behavior at the project's public entrypoint. A green test is evidence only for the behavior and exact version it exercised. Prefer KEEP if the current owner can run the same discriminating check. Before CHANGE specify the missing observation relative to the owner's evidence, its producer, consumer and minimal reuse or verification step. Public diagnosis, counterexample and a resolved handoff count as products. Background events cannot prove new work. Inspect already assigned products and whether they were adopted before issuing a similar order. Use only the selected candidate's allowed first tools and accessible sources. Preserve the final signer's opportunity to test and submit."""
)


def capability(w, rt, actor):
    patches = patch_refs(w, actor)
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
                for t in w._patch(pid)["task_snapshots"]
                if actor not in w.dynamic()["work"][t]["authors"]
            ]
            for pid in patches
            if w._artifact_current(w._patch(pid)) and w._patch(pid)["author"] != actor
        },
        review_patches=[
            p
            for p in patches
            if w._artifact_current(w._patch(p)) and w._review_scopes(actor, w._patch(p))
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
    has_owner = any(o["operation"] == "OWNER" and o["member"] == actor for o in ops)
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
    state["decision_key"] = graph.sha(
        ["assignment-contract-v267", state["decision_key"], sorted(state["candidates"])]
    )
    actors = set(w.available_workers()) - set(rt.stopped) - set(rt.work_ended)
    state["execution_access"] = {m: capability(w, rt, m) for m in sorted(actors)}
    final = w.final_validation("member_001")
    tests = list(w.audit_state()["tests"].values())
    state["project_graph"]["test_relevance"] = [
        dict(
            sequence=r["test_sequence"],
            by=r["worker_id"],
            selected=r["selection"],
            status=r["execution_status"],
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


def usable(state, c, plan):
    if administrative(c["operations"]):
        return
    refs, tools = selections(state, c)
    if plan["first_tool"] not in tools or plan["source"] not in refs:
        raise ValueError("product: the chosen first tool or source is unavailable to this worker")
    src = plan["source"]
    access = state["execution_access"].get(c["producer"], {})
    final = state["project_graph"].get("candidate_validation") or {}
    target = source_key(final["source_reference"]) if final.get("source_reference") else None
    exact_version = access.get("published_versions", {}).get(src, src)
    if src == final.get("tree_hash"):
        exact_version = target
    work = state["organization_graph"]["work"]
    abstract = set(work) | {r for t in work.values() for r in t["scope"]}
    if src not in abstract and plan["first_tool"] in {
        "read_file",
        "list_files",
        "locate_work",
        "search_repository",
        "run_tests",
        "open_patch_review",
        "run_patch_review_tests",
        "integrate_patch",
    }:
        if plan["first_tool"] == "run_tests":
            if exact_version != access.get("workspace") and not (
                exact_version == target
                and access.get("workspace_tree") == final.get("tree_hash")
                and bool(final.get("tree_hash"))
            ):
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
        if plan["first_tool"] in {"open_patch_review", "run_patch_review_tests"}:
            review_versions = {access["published_versions"][p] for p in review_grants(access, c)}
            if exact_version not in review_versions:
                raise ValueError("product: the worker has no review grant on the selected version")
        if plan["first_tool"] == "run_patch_review_tests" and exact_version not in {
            access["published_versions"][p] for p in access["opened_reviews"]
        }:
            raise ValueError("product: open this exact review candidate before testing it")
        if plan["first_tool"] == "integrate_patch" and exact_version not in {
            access["published_versions"][p] for p in access["incoming_patches"]
        }:
            raise ValueError(
                "product: integration needs a readable peer candidate not yet included"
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
    c = incumbent.checked(state, d)
    if c:
        usable(state, c, d["product"])
    return c


def packet(state):
    p = incumbent.packet(state)
    p["project"]["test_relevance"] = state["project_graph"]["test_relevance"]
    for key, ch in p["choices"].items():
        c = state["candidates"][key]
        ch["source_ids"], ch["possible_first_tools"] = selections(state, c)
    return p


ctx = {
    **vars(writer),
    "PROMPT": PROMPT,
    "checked": checked,
    "packet": packet,
    "schema": incumbent.schema,
}
compile_choice = clone_function(writer.compile_choice, ctx)
wire = clone_function(writer.wire, ctx)
assess = clone_function(
    writer.assess,
    {
        **ctx,
        "wire": wire,
        "compile_choice": compile_choice,
        "critic_wire": clone_function(writer.critic_wire, ctx),
        "repair_wire": clone_function(writer.repair_wire, ctx),
    },
)


def apply(w, rt, state, d):
    proposal = compile_choice(state, d)
    r = graph.activate(w, rt, {**state, "assignment_decision": d}, proposal)
    key = state["decision_key"]
    with w.store.lock():
        w.state = w.store.load()
        j = w.audit_state()["patch_journal"][key]
        if "decision" not in j:
            cutoff = r.get("assignment_cutoff", len(w.state["software_events"]))
            j.update(decision=deepcopy(d), after_sequence=cutoff, opportunity=rt.opportunities)
        for req in state["project_graph"].get("organization_requests", []):
            row = w.audit_state()["requests"].get(req["id"])
            if row and row["status"] == "pending":
                row.update(status="assessed", decision_key=key, choice=d["choice"])
        w.store.save(w.state)
    return r
