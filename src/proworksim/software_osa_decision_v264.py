"""The same action/version catalog is used by the O1 and O2 writer, critic and local repair."""

from . import software_osa_decision_v263 as initial
from .software_fixed_organization_clone_v131 import clone_function

snapshot, public_state, apply = initial.snapshot, initial.public_state, initial.apply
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
        o["operation"] == "OWNER" and o["member"] == actor for o in ops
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


def packet(state):
    p = initial.packet(state)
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
    return c


ctx = {
    **vars(initial),
    "packet": packet,
    "schema": schema,
    "checked": checked,
    "PROMPT": initial.PROMPT
    + " Cite formal IDs without appending explanations. Copy product.source and product.first_tool verbatim from the selected candidate's source_ids and possible_first_tools; put reasoning in new_finding or independent_basis. Preserve unaffected fields in repairs.",
}
compile_choice = clone_function(initial.compile_choice, ctx)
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
