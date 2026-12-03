"""The same action/version catalog is used by the O1 and O2 writer, critic and local repair."""

from . import software_osa_decision_v263 as initial
from .software_fixed_organization_clone_v131 import clone_function

snapshot, public_state = initial.snapshot, initial.public_state
TOOLS = (
    "read_file",
    "list_files",
    "read_task",
    "search_repository",
    "locate_work",
    "dynamic_status",
    "begin_work",
    "write_file",
    "replace_file",
    "fix_patch",
    "handoff_patch",
    "integrate_patch",
    "open_patch_review",
    "run_patch_review_tests",
    "run_tests",
    "read_work_event",
    "send_message",
    "record_public_check",
    "complete_work",
    "submit_integration",
    "staff_wait",
)


def selections(state, c):
    work = state["organization_graph"]["work"]
    ops = c["operations"]
    tids = {o["task"] for o in ops if o.get("task") in work}
    refs = (
        tids
        | {r for t in tids for r in work[t]["scope"]}
        | {o["patch"] for o in ops if o.get("patch")}
    )
    for t in tids:
        for row in state["obligation_graph"].get(t, {}).get("behavior_checks", []):
            sr = row.get("target_source")
            if sr:
                refs.add(sr["object_id"] + "/" + sr["version_id"])
    fv = state["project_graph"].get("candidate_validation") or {}
    refs.update(v for v in (fv.get("patch_id"), fv.get("tree_hash")) if v)
    if not refs:
        refs = set(work) | set(state["project_graph"])
    actor = c["producer"]
    owns = any(work[t]["owner"] == actor and not work[t]["completed"] for t in tids) or any(
        o["operation"] in {"OWNER", "SCOPE_WORK"} and o["member"] == actor for o in ops
    )
    tools = set(TOOLS)
    if not owns:
        tools -= {"begin_work", "write_file", "replace_file", "complete_work", "fix_patch"}
    if actor != "member_001":
        tools.discard("submit_integration")
    addressed = state["project_graph"].get("structural_facts", {}).get("handoffs", [])
    if not (
        fv.get("patch_id")
        or any(o.get("patch") for o in ops)
        or any(h.get("patch") and h.get("recipient") == actor for h in addressed)
    ):
        tools -= {"open_patch_review", "run_patch_review_tests", "integrate_patch", "handoff_patch"}
    return sorted(refs), sorted(tools)


def target_access(state, actor):
    project = state["project_graph"]
    final = project.get("candidate_validation") or {}
    source = final.get("source_reference") or {}
    if not source:
        return {}
    addressed = [
        r
        for r in (project.get("structural_facts") or {}).get("handoffs", [])
        if r["recipient"] == actor and r["source"] == source
    ]
    return dict(
        owner=final["target_member"],
        version=source["object_id"] + "/" + source["version_id"],
        tree_hash=final.get("tree_hash"),
        published_patch=final.get("patch_id"),
        addressed_patches=[r["patch"] for r in addressed],
        can_test_in_own_workspace=(
            actor == final["target_member"] or any(r.get("exact_tree") for r in addressed)
        ),
    )


def packet(state):
    p = initial.packet(state)
    p["final_test_access_by_producer"] = {
        actor: target_access(state, actor)
        for actor in sorted({c["producer"] for c in state["candidates"].values()})
    }
    for key, row in p["choices"].items():
        refs, tools = selections(state, state["candidates"][key])
        row.update(source_ids=refs, possible_first_tools=tools)
    return p


def schema(state):
    s = initial.schema(state)
    refs = set()
    for c in state["candidates"].values():
        refs.update(selections(state, c)[0])
    props = s["properties"]["product"]["properties"]
    props["first_tool"] = {"enum": list(TOOLS)}
    props["source"] = {"enum": sorted(refs)} if refs else {"type": "string", "minLength": 1}
    return s


def checked(state, d):
    c = initial.checked(state, d)
    if c:
        refs, tools = selections(state, c)
        if d["product"]["source"] not in refs or d["product"]["first_tool"] not in tools:
            raise ValueError(
                "product: copy the source ID and tool name from this selected candidate"
            )
        plan = d["product"]
        access = target_access(state, c["producer"])
        targets = {access.get("version"), access.get("tree_hash"), access.get("published_patch")}
        if (
            access
            and plan["kind"] in {"validation", "counterexample", "integration"}
            and plan["source"] in targets
            and plan["first_tool"] == "run_tests"
            and not access["can_test_in_own_workspace"]
        ):
            raise ValueError(
                "product: run_tests runs in the producer's current workspace. "
                "Request publication or open the exact published review target first. "
                "An independent baseline check can use a requirement as its source."
            )
    return c


ctx = {
    **vars(initial),
    "packet": packet,
    "schema": schema,
    "checked": checked,
    "PROMPT": initial.PROMPT
    + " Cite formal IDs without appending explanations. Copy product.source and product.first_tool verbatim from the selected candidate's source_ids and possible_first_tools. A tree hash or private version identifies the target but grants no access. Consult final_test_access_by_producer: an independent reader may inspect public code, ask the owner to publish and address a patch, or review an accessible patch. run_tests alone runs that member's own workspace. Put reasoning in new_finding or independent_basis. Preserve unaffected fields in repairs.",
}
compile_choice = clone_function(initial.compile_choice, ctx)
apply = clone_function(initial.apply, {**vars(initial), "compile_choice": compile_choice})
wire = clone_function(initial.wire, ctx)
assess = clone_function(
    initial.assess,
    {
        **ctx,
        "wire": wire,
        "compile_choice": compile_choice,
        "critic_wire": clone_function(initial.critic_wire, ctx),
        "repair_wire": clone_function(initial.repair_wire, ctx),
    },
)
