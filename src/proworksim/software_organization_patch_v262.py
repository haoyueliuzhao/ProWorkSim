"""Single checked OrganizationPatch execution path and durable before/after evidence."""

from copy import deepcopy

from . import software_workflow_policy_v261 as prior
from .software_fixed_organization_clone_v131 import clone_function
from .software_organization_patch_v247 import sha, snapshot, op, candidate, PROJECT

ctrl = prior.ctrl
EXTRA = {
    "SCOPE_WORK": "D2",
    "REMOVE_ROLE": "D1",
    "REMOVE_LINK": "D3",
    "REMOVE_DEPENDENCY": "D4",
    "REORDER": "D4",
    "HANDOFF": "D6",
    "PRIORITIZE": "D7",
    "RELEASE": "D7",
}


def edit(kind, member, **fields):
    return dict(operation=kind, dimension=EXTRA[kind], member=member, **fields)


def alternatives(w, rt, arm):
    if arm == "K":
        return {}
    g = snapshot(w)
    live = (
        {m for m, status in g["members"].items() if status == "live"}
        - set(rt.stopped)
        - set(rt.work_ended)
    )
    found = {}

    def offer(ops, a, b, product):
        if {a, b} <= live:
            key = sha(ops)[:16]
            found[key] = {
                **candidate(ops, a, b, product),
                "contract_edit": True,
                "base_version": g["version"],
                "target_version": g["version"] + len(ops),
                "reserved_worker_actions": [o["member"] for o in ops if o["operation"] == "TURN"],
            }

    roles = g["roles"]
    if hasattr(w, "file_scope_offers"):
        for grant in w.file_scope_offers():
            producer = grant["member"]
            owner = g["work"][grant["task"]]["owner"]
            offer(
                [
                    grant,
                    op("LINK", member=producer, peer=owner, task=grant["package"]),
                    op("TURN", member=producer),
                ],
                producer,
                owner,
                "fixed patch on the assigned files",
            )
    if getattr(w, "coding_products", False) and "member_001" in live:
        from .software_candidate_history import unpublished, share_state

        for actor in sorted(live - {"member_001"} - set(g["priority"])):
            if unpublished(w, actor):
                version = share_state(w, actor)["version"]
                if rt.roles[actor].get("publication_request") == version:
                    continue
                offer(
                    [op("TURN", member=actor, role="release_candidate", version=version)],
                    actor,
                    "member_001",
                    f"Give author a turn to decide whether to publish {version} for signer review",
                )
    if hasattr(w, "can_retest"):
        from .software_repair_cycle import turns
        for actor, detail, purpose in turns(w, rt, live, g["priority"]):
            offer([op("TURN", member=actor, **detail)], actor, "member_001", purpose)
    pending = set(w.control().get("verification_jobs", {}))
    for key, (tid, m, role) in roles.items():
        if tid not in g["work"]:
            continue
        owner = g["work"][tid]["owner"]
        if not pending or g["work"][tid]["completed"]:
            offer(
                [edit("REMOVE_ROLE", m, task=tid, key=key, role=role)],
                m,
                owner,
                "end a scoped duty",
            )

    def open_leaf(t):
        p = g["work"][t]
        return (
            not p["children"]
            and not p["authors"]
            and not p["completed"]
            and t not in w.dynamic()["active_work"].values()
        )

    for t, p in g["work"].items():
        owner = p["owner"]
        # A started but still unedited leaf can be released. Reversing the
        # direction would create a new prerequisite, so keep its tighter rule.
        releasable = (
            getattr(w, "allow_active_release", False)
            and not p["children"]
            and not p["authors"]
            and not p["completed"]
        )
        if not open_leaf(t) and not releasable:
            continue
        for upstream in p["dependencies"]:
            offer(
                [edit("REMOVE_DEPENDENCY", owner, task=t, upstream=upstream)],
                owner,
                owner,
                "release an unnecessary prerequisite",
            )
            if (
                open_leaf(t)
                and open_leaf(upstream)
                and not g["work"][upstream]["dependencies"]
                and p["dependencies"] == [upstream]
            ):
                other = g["work"][upstream]["owner"]
                # The original relation is the only outgoing prerequisite of t; test new graph for cycles.
                offer(
                    [edit("REORDER", owner, task=t, upstream=upstream)],
                    owner,
                    other,
                    "reverse unstarted work order",
                )
    for t, a, b in g["collaboration"]:
        if a >= b:
            continue
        wrow = g["work"][t]
        if {a, b} == {wrow["reviewer"], wrow["owner"]} or any(
            x[0] == t and x[1] in (a, b) for x in roles.values()
        ):
            continue
        if any(
            r.get("status") == "pending" and t in r["tasks"]
            for r in w.control().get("channel_requests", {}).values()
        ):
            continue
        offer(
            [edit("REMOVE_LINK", a, peer=b, task=t)],
            a,
            b,
            "release a completed collaboration channel",
        )
    for m in dict.fromkeys(g["priority"]):
        if m not in live:
            continue
        if g["priority"][0] != m:
            offer([edit("PRIORITIZE", m)], m, m, "advance an already reserved turn")
        if g["priority"].count(m) > 1:
            offer([edit("RELEASE", m)], m, m, "release a duplicate pending reservation")
    for p in w._software()["patches"].values():
        if not w._artifact_current(p):
            continue
        a = p["author"]
        for tid in p["task_snapshots"]:
            for b in sorted(live - {a}):
                if w._handoff_to(p, b) or not w._work_link(tid, a, b):
                    continue
                if not all(w._work_link(t, a, b) for t in p["task_snapshots"]):
                    continue
                role = "handoff:" + p["patch_id"] + ":" + b
                if role in [v[2] for v in roles.values() if v[:2] == [tid, a]]:
                    continue
                offer(
                    [
                        edit("HANDOFF", a, task=tid, patch=p["patch_id"], recipient=b),
                        op("TURN", member=a),
                    ],
                    a,
                    b,
                    "addressed immutable patch",
                )
    return found


def validate(w, rt, arm, c):
    operations = c["operations"]
    if getattr(w, "coding_products", False) and c.get("contract_edit"):
        from . import software_product_flow as flow

        if flow.would_block_own_input(snapshot(w)["work"], operations):
            raise ValueError(flow.BLOCKED)
    if c.get("contract_edit"):
        if alternatives(w, rt, arm).get(sha(operations)[:16]) != c:
            raise ValueError("Stale organization edit or unsafe removal")
        ctrl.validate(
            w, rt, arm, {**c, "operations": [o for o in operations if o["operation"] == "TURN"]}
        )
        return
    prior.validate(w, rt, arm, c)
    for o in operations:
        if o["operation"] in {"PAUSE", "RETIRE"}:
            m = o["member"]
            if hasattr(w, "outstanding_exit_work") and w.outstanding_exit_work(m):
                raise ValueError(
                    "Member has an outstanding assignment or an unhandled addressed product"
                )
            # A published contribution can still be in flight. Preserve its custodian and recipient.
            for p in w._software()["patches"].values():
                if p["author"] != m or not w._artifact_current(p):
                    continue
                _, _, final = w._bundle("member_001")
                if p["patch_id"] not in final["included_patch_ids"]:
                    raise ValueError("A member still has an unadopted public contribution")
            if any(
                r.get("status") == "pending" and m in (r["sender"], r.get("recipient"))
                for r in w.control().get("channel_requests", {}).values()
            ):
                raise ValueError("Unresolved delivery request")
        if o["operation"] == "JOIN" and not any(
            x.get("member") == o["member"]
            and x["operation"] in {"OWNER", "VERIFY", "ROLE", "INTEGRATE"}
            for x in operations
        ):
            raise ValueError("A new member needs a distinct work product")


def execute(w, o, reason):
    name = o["operation"]
    m = o["member"]
    t = o.get("task")
    if name not in EXTRA:
        if hasattr(w, "record_work_transition") and name in {"OWNER", "MERGE"}:
            previous_owner = w._task(t)["owner"]
            children = list(w.dynamic()["work"][t]["children"])
            result = prior.execute(w, o, reason)
            w.record_work_transition(o, previous_owner, children)
            return result
        return prior.execute(w, o, reason)
    old = w._operation_context
    w._operation_context = {
        **old,
        "operation_id": "osa:" + w._workflow_decision + ":" + sha(o)[:16],
    }
    try:
        roles = w.control()["roles"]
        if name == "SCOPE_WORK":
            w.create_file_scope(o, reason)
        elif name == "REMOVE_ROLE":
            del roles[o["key"]]
        elif name == "REMOVE_LINK":
            edges = w.dynamic()["collaboration"]
            edges[:] = [
                edge for edge in edges if not (edge[0] == t and set(edge[1:]) == {m, o["peer"]})
            ]
        elif name in {"REMOVE_DEPENDENCY", "REORDER"}:
            u = o["upstream"]
            w._action_change_dependency(m, PROJECT, t, u, "remove", reason)
            if name == "REORDER":
                w._action_change_dependency(w._task(u)["owner"], PROJECT, u, t, "add", reason)
        elif name == "HANDOFF":
            roles[f"{t}/{m}/HANDOFF"] = [t, m, "handoff:" + o["patch"] + ":" + o["recipient"]]
        elif name == "PRIORITIZE":
            q = w.control()["priority"]
            q.remove(m)
            q.insert(0, m)
        elif name == "RELEASE":
            w.control()["priority"].remove(m)
        w._event_dynamic(m, "organization_edit", operation=o, reason=reason)
    finally:
        w._operation_context = old


activate_native = clone_function(
    ctrl.apply, {**vars(ctrl), "validate": validate, "execute_operation": execute}
)


def activate(w, rt, state, proposal):
    key = state["decision_key"]
    with w.store.lock():
        w.state = w.store.load()
        journal = w.audit_state()["patch_journal"]
        claim = sha(proposal)
        if key in journal and journal[key]["proposal_hash"] != claim:
            raise ValueError("Conflicting patch replay")
        if key not in journal:
            source = snapshot(w)
            if sha(source) != state["base_hash"]:
                raise ValueError("Organization changed after selection")
            journal[key] = dict(
                source=source,
                patch=deepcopy(proposal["organization_patch"]),
                proposal_hash=claim,
                expected=deepcopy(proposal["expected_contribution"]),
                status="prepared",
            )
            if hasattr(w, "receiver_baseline") and proposal["decision"]["action"] == "CHANGE":
                member = proposal["expected_contribution"]["consumer"]
                journal[key]["receiver_before"] = w.receiver_baseline(member)
            w.store.save(w.state)
    w._workflow_decision = key
    try:
        result = activate_native(w, rt, state, proposal)
    except (ValueError, KeyError, TypeError) as error:
        with w.store.lock():
            w.state = w.store.load()
            w.audit_state()["patch_journal"][key].update(
                status="rejected", reason=str(error), observed=snapshot(w)
            )
            w.store.save(w.state)
        raise
    finally:
        del w._workflow_decision
    with w.store.lock():
        w.state = w.store.load()
        entry = w.audit_state()["patch_journal"][key]
        if "receipt" not in entry:
            entry.update(status=result["status"], receipt=deepcopy(result), observed=snapshot(w))
            w.store.save(w.state)
    return result
