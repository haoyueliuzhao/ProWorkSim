"""Evidence-bound structural alternatives for the managed OSA organization menu."""

from copy import deepcopy
import json

from jsonschema import Draft202012Validator

from . import software_organization_patch_v247 as controller
from . import software_organization_intent_v248_6 as compiler
from . import software_osa_evidence_v253 as selection
from . import software_osa_primary_v256_6 as prior
from .software_fixed_organization_clone_v131 import clone_function
from .software_membership_v247 import POOL

old = prior.old
snapshot = controller.snapshot
op = controller.op
FINAL_OWNER = POOL[0]  # The current delivery contract's actual submitter.
ADOPTED = "continue_adopted_version"


def public_facts(world, runtime):
    """Only identities, public handoffs, and adoption predicates leave the world."""
    graph = snapshot(world)
    sw = world._software()
    live = {m for m, status in graph["members"].items() if status == "live"}
    available = live - set(runtime.stopped) - set(runtime.work_ended)
    latest = {}
    for e in world.state["software_events"]:
        if e["kind"] == "handoff" and e.get("recipient") in available:
            latest[e["patch_id"], e["recipient"]] = e
    versions = {
        t: world.org_current_identity(v["owner"])["source_reference"]
        for t, v in graph["work"].items()
        if not v["children"] and v["owner"] in live
    }
    handoffs = []
    for (pid, recipient), event in latest.items():
        patch = sw["patches"][pid]
        if event["actor_id"] != patch["author"] or not world._artifact_current(patch):
            continue
        try:
            world._task_revisions(patch)
        except ValueError:
            continue
        _, _, bundle = world._bundle(recipient)
        included = pid in bundle["included_patch_ids"]
        for task in patch["task_snapshots"]:
            if versions.get(task) != patch["source_reference"]:
                continue
            handoffs.append(
                dict(
                    task=task,
                    patch=pid,
                    author=patch["author"],
                    recipient=recipient,
                    source=patch["source_reference"],
                    sequence=event["sequence"],
                    adopted=included,
                    exact_tree=included
                    and not world._conflicts(recipient)
                    and world._same_contents(recipient, world.org_patch_identity(pid)),
                )
            )
    pending = set()
    for key in ("transfer_offers", "joint_offers"):
        store = sw if key == "transfer_offers" else world.dynamic()
        pending.update(
            o.get("task_id") for o in store.get(key, {}).values() if o.get("status") == "pending"
        )
    return dict(
        available=sorted(available),
        active_work=dict(world.dynamic()["active_work"]),
        owner_versions=versions,
        handoffs=handoffs,
        pending_transfers=sorted(t for t in pending if t),
        final_submitter=FINAL_OWNER,
    )


def persistent_failure(project, task, ref):
    incident = project.get("incident") or {}
    versions = incident.get("tested_versions") or []
    return bool(
        ref
        and incident.get("package") == task
        and incident.get("target")
        and len(set(incident.get("receipts", []))) >= 2
        and ref in versions
        and len({v["version_id"] for v in versions if v.get("object_id") == ref["object_id"]}) >= 2
    )


def alternatives(state, facts):
    """Propose alternative assignments; a possible ordering is not an observed dependency."""
    graph = state["organization_graph"]
    work = graph["work"]
    available = set(facts["available"])
    active = facts["active_work"]
    leaves = {t: w for t, w in work.items() if not w["children"] and not w["completed"]}
    result = {}
    if state["condition"] == "K":
        return result

    def offer(family, ops, producer, consumer, product, first, next_step):
        turns = [x["member"] for x in ops if x["operation"] == "TURN"]
        n = len(turns) + len(graph["priority"])
        budget = state["resources"]
        if n * controller.CALL_BOUND > budget["available_tokens"] or n > min(
            budget["remaining_attempts"], budget["remaining_decisions"]
        ):
            return
        key = controller.sha(ops)[:16]
        result[key] = dict(
            **controller.candidate(ops, producer, consumer, product),
            base_version=graph["version"],
            target_version=graph["version"] + len(ops),
            reserved_worker_actions=turns,
            family=family,
            next_action=first,
            completion_evidence=next_step,
        )

    # Edited work stays with its author until a successor has actually received the exact tree.
    for t, w in leaves.items():
        owner, ref = w["owner"], facts["owner_versions"].get(t)
        if owner not in available or owner not in w["authors"] or t in facts["pending_transfers"]:
            continue
        failure = persistent_failure(state["project_graph"], t, ref)
        addressed = {
            h["recipient"]: h
            for h in facts["handoffs"]
            if h["task"] == t and h["author"] == owner and h["source"] == ref
        }
        peers = available - {owner, w["reviewer"]}
        if failure and state["condition"] == "O-DYNAMIC" and POOL[2] not in graph["members"]:
            peers.add(POOL[2])
        for peer in sorted(peers):
            joining = peer not in available
            free_reviewers = available - {owner, peer, *w["authors"]}
            # Another person must be eligible to review if both outgoing and incoming workers edit.
            if not free_reviewers or (peer in active and active[peer] != t):
                continue
            h = addressed.get(peer)
            link = op("LINK", member=owner, peer=peer, task=t)
            if h and h["adopted"] and h["exact_tree"]:
                ops = [
                    op(
                        "OWNER",
                        member=peer,
                        task=t,
                        role=ADOPTED,
                        previous=owner,
                        patch=h["patch"],
                        source=ref,
                    ),
                    link,
                    op("TURN", member=peer),
                ]
                offer(
                    "transfer_adopted_work",
                    ops,
                    peer,
                    owner,
                    "continued work on the adopted version",
                    "begin_work",
                    "The successor edits under its own identity; retain all prior authors.",
                )
            elif failure and not h:
                prepare = op(
                    "ROLE", member=owner, task=t, role="handoff", successor=peer, source=ref
                )
                if prepare in facts.get("handover_orders", []):
                    continue
                ops = ([op("JOIN", member=peer)] if joining else []) + [
                    prepare,
                    link,
                    op("TURN", member=owner),
                    op("TURN", member=peer),
                ]
                offer(
                    "prepare_handover",
                    ops,
                    owner,
                    peer,
                    "an immutable version for a possible successor",
                    "fix_patch then handoff_patch",
                    "Owner stays in office. Reassess after addressed adoption.",
                )

    for h in facts["handoffs"]:
        t, author, receiver = h["task"], h["author"], h["recipient"]
        if t not in work or {author, receiver} - available or author == receiver or h["adopted"]:
            continue
        w = work[t]
        if w["owner"] != author or facts["owner_versions"].get(t) != h["source"]:
            continue
        downstream = any(v["owner"] == receiver and t in v["dependencies"] for v in leaves.values())
        staged = any(
            x.get("task") == t and x.get("successor") == receiver and x.get("source") == h["source"]
            for x in facts.get("handover_orders", [])
        )
        if receiver != FINAL_OWNER and not downstream and not staged:
            continue
        role = "integrate:" + h["patch"]
        if graph["roles"].get(f"{t}/{receiver}/INTEGRATE") == [t, receiver, role]:
            continue
        ops = [
            op(
                "INTEGRATE",
                member=receiver,
                task=t,
                role=role,
                patch=h["patch"],
                source=h["source"],
            ),
            op("LINK", member=receiver, peer=author, task=t),
            op("TURN", member=receiver),
        ]
        offer(
            "integrate_addressed_patch",
            ops,
            receiver,
            author,
            "an integration receipt and a test of the resulting tree",
            "integrate_patch",
            "Inspect conflicts, test the resulting version and report; submission remains explicit.",
        )

    for parent in work.values():
        siblings = [t for t in parent["children"] if t in leaves]
        for up in siblings:
            u = work[up]
            owner = u["owner"]
            if owner not in available or not (u["authors"] or active.get(owner) == up):
                continue
            for down in siblings:
                d = work[down]
                if (
                    up == down
                    or d["owner"] != owner
                    or d["authors"]
                    or down in active.values()
                    or set(d["scope"]) & set(u["scope"])
                    or down in facts["pending_transfers"]
                    or d["dependencies"]
                    or up in descendants(work, down)
                ):
                    continue
                for peer in sorted(available - {owner, d["reviewer"]} - set(active)):
                    ops = [
                        op("OWNER", member=peer, task=down, role="implement"),
                        op("DEPEND", member=peer, task=down, upstream=up),
                        op("LINK", member=owner, peer=peer, task=up),
                        op("LINK", member=peer, peer=owner, task=down),
                        op("TURN", member=owner),
                        op("TURN", member=peer),
                    ]
                    offer(
                        "delegate_with_prerequisite",
                        ops,
                        owner,
                        peer,
                        "upstream version for a separately owned downstream package",
                        "work_readiness",
                        "Choose only if downstream needs that product. Complete, hand off and adopt it before downstream edits.",
                    )
    return result


def descendants(work, task):
    """All packages which depend transitively on task."""
    found = set()
    pending = [task]
    while pending:
        target = pending.pop()
        for t, w in work.items():
            if target in w["dependencies"] and t not in found:
                found.add(t)
                pending.append(t)
    return found


def current_facts(world, runtime):
    facts = public_facts(world, runtime)
    facts["handover_orders"] = [
        op
        for r in world.control()["receipts"].values()
        if r["status"] == "CHANGE"
        for op in r["completed"]
        if op.get("successor") and op.get("role") == "handoff"
    ]
    return facts


def validate(world, runtime, arm, candidate):
    # The native validator handles projected ownership, acyclicity, live endpoints and turn reservations.
    # A previously authored package has one new exception, requiring actual adoption in the locked world.
    if candidate.get("family"):
        facts = current_facts(world, runtime)
        state = dict(
            organization_graph=snapshot(world),
            resources=runtime.team_budget.snapshot(),
            condition=arm,
            project_graph=candidate.get("trigger_evidence", {}),
        )
        key = controller.sha(candidate["operations"])[:16]
        eligible = alternatives(state, facts).get(key)
        if not eligible or any(
            candidate[k] != eligible[k]
            for k in ("family", "operations", "producer", "consumer", "artifact")
        ):
            raise ValueError("Structural arrangement no longer executable on the current version")
        if candidate["family"] == "transfer_adopted_work":
            # Existing OWNER execution transfers responsibility and clears the old active context.
            # Independently verify the exact transition above, then validate all ordinary operations.
            candidate = {
                **candidate,
                "operations": [x for x in candidate["operations"] if x.get("role") != ADOPTED],
            }
    controller.validate(world, runtime, arm, candidate)


activate = clone_function(controller.apply, {**vars(controller), "validate": validate})


def extend(state, facts, *, expanded=True):
    state = deepcopy(state)
    state["project_graph"]["structural_facts"] = facts
    if expanded:
        extra = alternatives(state, facts)
        for c in extra.values():
            if c["family"] == "prepare_handover":
                c["trigger_evidence"] = {"incident": state["project_graph"]["incident"]}
        state["candidates"].update(extra)
    state["decision_key"] = controller.sha(
        [state["decision_key"], facts, sorted(state["candidates"])]
    )
    return state


def public_state(world, runtime, evidence, arm):
    state = extend(prior.public_state(world, runtime, evidence, arm), current_facts(world, runtime))
    for key, c in list(state["candidates"].items()):
        if c.get("family"):
            try:
                validate(world, runtime, arm, c)
            except ValueError:
                del state["candidates"][key]
    state["decision_key"] = controller.sha([state["decision_key"], sorted(state["candidates"])])
    return state


def ordinary_state(state):
    return {
        **state,
        "candidates": {key: c for key, c in state["candidates"].items() if not c.get("family")},
    }


def wire(state):
    req = prior.wire(ordinary_state(state))
    schema = req["tools"][0]["function"]["parameters"]
    props = schema["properties"]
    jobs = {key: c for key, c in state["candidates"].items() if c.get("family")}
    props["choice"]["enum"].extend(jobs)
    job_plan = compiler.obj(use=prior.TEXT, verification=prior.TEXT, stop_if=prior.TEXT)
    old_plan = props["work_plan"]
    props["work_plan"] = {"oneOf": [old_plan, job_plan]}
    schema.setdefault("allOf", []).append(
        {
            "if": {"properties": {"choice": {"enum": list(jobs)}}},
            "then": {"properties": {"work_plan": job_plan}},
            "else": {"properties": {"work_plan": old_plan}},
        }
        if jobs
        else {"properties": {"work_plan": old_plan}}
    )
    req["messages"][1]["content"] = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    req["messages"][0]["content"] += (
        "\nA bare candidate ID with a family is a structural work order. For that choice only, "
        "work_plan contains exactly use, verification and stop_if; the controller supplies the named "
        "actor, version and first action. Explain which upstream product the downstream worker needs "
        "before introducing a dependency. Preparing handover leaves ownership unchanged. An independent "
        "review differs from integrating a patch. Only the contracted submitter can submit. "
        "For every slash-delimited choice use the ordinary primary-check work plan described above."
    )
    return req


def compile_choice(state, args):
    cand = state["candidates"].get(args.get("choice"), {})
    if not cand.get("family"):
        base = ordinary_state(state)
        return compiler.compile_intent(base, prior.intent(base, args))
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    work = args["work_plan"]
    adapted = dict(args)
    del adapted["work_plan"]
    adapted["change_plan"] = dict(
        intended_use=work["use"],
        verification=work["verification"],
        failure_condition=work["stop_if"],
        first_action=cand["next_action"],
        subsequent_actions=[cand["completion_evidence"]],
        preconditions=["Use the named work package and source recorded with the operation."],
    )
    return compiler.compile_intent(state, selection.intent(state, adapted))


def apply(world, runtime, state, args):
    if not state["candidates"].get(args.get("choice"), {}).get("family"):
        return prior.apply(world, runtime, ordinary_state(state), args)
    return activate(world, runtime, state, compile_choice(state, args))


def structural_event(world, runtime, event):
    """Wake the strategist at the actual handoff or adoption which makes a next step possible."""
    decision = event.get("decision") or {}
    reply = event.get("response") or {}
    if not reply.get("ok") or decision.get("action") not in {"handoff_patch", "integrate_patch"}:
        return None
    value = reply.get("result") or {}
    pid = value.get("patch_id")
    if not pid or not reply.get("command_id"):
        return None
    facts = current_facts(world, runtime)
    state = dict(
        organization_graph=snapshot(world),
        resources=runtime.team_budget.snapshot(),
        condition="O-FIXED",
        project_graph={},
    )
    for c in alternatives(state, facts).values():
        op = c["operations"][0]
        if op.get("patch") == pid and (
            (
                decision["action"] == "handoff_patch"
                and c["family"] == "integrate_addressed_patch"
                and value.get("recipient") == op["member"]
            )
            or (
                decision["action"] == "integrate_patch"
                and c["family"] == "transfer_adopted_work"
                and event.get("worker_id") == op["member"]
            )
        ):
            return dict(
                tool=decision["action"],
                command=reply["command_id"],
                patch=pid,
                task=op["task"],
                recipient=op["member"],
                available_transition=c["family"],
            )
    return None


class Observer(prior.Observer):
    def observe(self, outcome, facts):
        observed = super().observe(outcome, facts)
        if self.condition != "coverage" or self.w.protocol()["terminal"]:
            return observed
        edge = structural_event(self.w, self.rt, outcome)
        if edge:
            return {
                **(observed or {}),
                "coverage": (observed or {}).get("coverage")
                or self.envelope("structural transition"),
                "work_event": (facts or {}).get("work_event") or edge,
                "structural_transition": edge,
            }
        return observed
