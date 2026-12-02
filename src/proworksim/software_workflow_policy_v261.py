"""OSA can authorize scoped communication and hand over separately reviewed versions."""

import json

from jsonschema import Draft202012Validator

from . import software_osa_structural_v260_1 as base
from .software_fixed_organization_clone_v131 import clone_function

structural = base.structural
ctrl = structural.controller
snapshot = ctrl.snapshot
POOL = structural.POOL


def extra_candidates(w, rt, arm, project):
    graph = snapshot(w)
    facts = structural.current_facts(w, rt)
    available = set(facts["available"])
    candidates = {}

    def offer(family, ops, producer, consumer, artifact, first, evidence, **binding):
        c = dict(
            **ctrl.candidate(ops, producer, consumer, artifact),
            family=family,
            next_action=first,
            completion_evidence=evidence,
            base_version=graph["version"],
            target_version=graph["version"] + len(ops),
            reserved_worker_actions=[x["member"] for x in ops if x["operation"] == "TURN"],
            **binding,
        )
        ordinary = [op for op in ops if op.get("role") != structural.ADOPTED]
        try:
            ctrl.validate(w, rt, arm, {**c, "operations": ordinary})
        except ValueError:
            return
        candidates[ctrl.sha(ops)[:16]] = c

    for r in w.control().get("channel_requests", {}).values():
        a, b = r["sender"], r["recipient"]
        if r["status"] != "pending" or not {a, b} <= available:
            continue
        missing = [t for t in r["tasks"] if t in graph["work"] and not w._work_link(t, a, b)]
        if not missing or not set(r["tasks"]) <= graph["work"].keys():
            continue
        if r["patch_id"] and not w._artifact_current(w._patch(r["patch_id"])):
            continue
        ops = [ctrl.op("LINK", member=a, peer=b, task=t, request=r["id"]) for t in missing]
        ops.append(ctrl.op("TURN", member=a))
        offer(
            "grant_channel",
            ops,
            a,
            b,
            "authorized package channel",
            r["tool"],
            "Sender retries; the addressed delivery receipt establishes arrival.",
            request=r["id"],
        )

    if len(available) != 2:
        return candidates
    for tid, p in graph["work"].items():
        owner = p["owner"]
        if (
            p["children"]
            or p["completed"]
            or set(p["authors"]) != {owner}
            or owner not in available
            or tid in facts["pending_transfers"]
        ):
            continue
        (peer,) = available - {owner}
        if facts["active_work"].get(peer) not in (None, tid):
            continue
        ref = facts["owner_versions"][tid]
        hand = next(
            (
                h
                for h in reversed(facts["handoffs"])
                if h["task"] == tid
                and h["author"] == owner
                and h["recipient"] == peer
                and h["source"] == ref
            ),
            None,
        )
        link = ctrl.op("LINK", member=owner, peer=peer, task=tid)
        if hand and hand["adopted"] and hand["exact_tree"]:
            review = w.handover_base_review(tid, hand["patch"], peer)
            if not review:
                continue
            move = ctrl.op(
                "OWNER",
                member=peer,
                task=tid,
                role=structural.ADOPTED,
                previous=owner,
                patch=hand["patch"],
                source=ref,
                base_review=review,
                delta_reviewer=owner,
            )
            offer(
                "transfer_adopted_work",
                [move, link, ctrl.op("TURN", member=peer)],
                peer,
                owner,
                "successor contribution on the independently reviewed base",
                "begin_work",
                "The predecessor reviews only the successor delta from the accepted base.",
                dual=True,
            )
        elif not hand and structural.persistent_failure(project, tid, ref):
            prepare = ctrl.op(
                "ROLE", member=owner, task=tid, role="handoff", successor=peer, source=ref
            )
            if prepare not in facts["handover_orders"]:
                offer(
                    "prepare_handover",
                    [prepare, link, ctrl.op("TURN", member=owner), ctrl.op("TURN", member=peer)],
                    owner,
                    peer,
                    "immutable handover base",
                    "fix_patch",
                    "Successor opens, tests, reviews and adopts this exact base before transfer.",
                    dual=True,
                    trigger_evidence={"incident": project["incident"]},
                )
    return candidates


def public_state(w, rt, evidence, arm):
    state = base.public_state(w, rt, evidence, arm)
    project = state["project_graph"]
    requests = list(w.control().get("channel_requests", {}).values())
    if requests:
        project["channel_requests"] = [{**r} for r in requests if r["status"] == "pending"]
    state["candidates"].update(extra_candidates(w, rt, arm, project))
    state["decision_key"] = ctrl.sha(
        [state["decision_key"], project.get("channel_requests"), sorted(state["candidates"])]
    )
    return state


def regular(state):
    return {
        **state,
        "candidates": {
            k: c for k, c in state["candidates"].items() if c.get("family") != "grant_channel"
        },
    }


def wire(state):
    req = base.wire(regular(state))
    schema = req["tools"][0]["function"]["parameters"]
    props = schema["properties"]
    simple = ["KEEP", "ABSTAIN"] + [
        k for k, c in state["candidates"].items() if c.get("family") == "grant_channel"
    ]
    props["choice"]["enum"] = simple + props["choice"]["enum"]
    schema["required"] = [
        k for k in schema["required"] if k not in {"work_plan", "coordination_cost"}
    ]
    schema["allOf"] = [
        {
            "if": {"properties": {"choice": {"enum": simple}}},
            "then": {"not": {"required": ["work_plan"]}},
            "else": {"required": ["coordination_cost", "work_plan"]},
        }
    ]
    public = json.loads(req["messages"][1]["content"])
    public["maintain_or_defer"] = ["KEEP", "ABSTAIN"]
    public["channel_grants"] = {k: state["candidates"][k] for k in simple[2:]}
    req["messages"][1]["content"] = json.dumps(public, ensure_ascii=False, separators=(",", ":"))
    req["messages"][0]["content"] = (
        "You are the independent organization strategist. Use public project evidence, outstanding obligations, "
        "the live organization and remaining resources. First identify the engineering state, then what work "
        "remains uncovered. Compare responsibility, recipient use and coordination cost. D0 membership, D1 duties, "
        "D2 package ownership or partition, D3 collaboration, D4 dependencies, D5 independent verification, "
        "D6 integration and submission, D7 resources and turns. A failure does not force a change. "
        "Plain KEEP or ABSTAIN requires choice, reason, assessment citing public evidence, and reevaluation; "
        "name missing evidence when deferring. A channel_grants ID uses the same short form to authorize only "
        "the listed work link and a sender turn. Actual delivery requires a subsequent send. For a different "
        "assignment or for an explicit new check by the incumbent, copy a complete select_one_of or incumbent_choices "
        "token, supply coordination_cost and work_plan. Use the exact first_tool on a structural offer. Bind primary_check "
        "to a public invocation, a source and its expected behavior. Specify distinct follow-ups for check outcomes. "
        "A two-worker takeover requires the successor to review, test and adopt the exact base; the predecessor reviews "
        "only subsequent changes. Work occurs through actual Worker actions. Return one activate_organization call."
    )
    return req


def execute(w, op, reason):
    previous = w._operation_context
    w._operation_context = {
        **previous,
        "operation_id": "osa:" + w._workflow_decision + ":" + ctrl.sha(op)[:16],
    }
    try:
        ctrl.execute_operation(w, op, reason)
        if op.get("base_review"):
            tid = op["task"]
            w.dynamic()["work"][tid]["reviewer"] = op["delta_reviewer"]
            w.control().setdefault("review_bases", {})[tid] = dict(
                patch=op["patch"],
                review=op["base_review"],
                predecessor=op["previous"],
                successor=op["member"],
                work_epoch=w.epoch(tid),
            )
        if op.get("request"):
            r = w.control()["channel_requests"][op["request"]]
            if all(w._work_link(t, r["sender"], r["recipient"]) for t in r["tasks"]):
                r["status"] = "granted"
    finally:
        w._operation_context = previous


def validate(w, rt, arm, candidate):
    if candidate.get("dual") or candidate.get("family") == "grant_channel":
        key = ctrl.sha(candidate["operations"])[:16]
        if (
            extra_candidates(w, rt, arm, candidate.get("trigger_evidence", {})).get(key)
            != candidate
        ):
            raise ValueError("The package, exact handover or channel eligibility changed")
        return
    structural.validate(w, rt, arm, candidate)


activate = clone_function(
    ctrl.apply, {**vars(ctrl), "validate": validate, "execute_operation": execute}
)


def apply(w, rt, state, args):
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    choice = args["choice"]
    channel = state["candidates"].get(choice, {}).get("family") == "grant_channel"
    if choice in {"KEEP", "ABSTAIN"} or channel:
        intent = dict(
            assessment=args["assessment"],
            decision=dict(
                action="CHANGE" if channel else choice,
                candidate_id=choice if channel else "none",
                reason=args["reason"],
            ),
            reevaluation=args["reevaluation"],
            coordination_cost=args.get(
                "coordination_cost",
                dict(
                    estimated_input_tokens=0,
                    estimated_output_tokens=0,
                    reason="No optional model cost estimate supplied; actual calls are metered.",
                ),
            ),
        )
        if channel:
            c = state["candidates"][choice]
            intent["change_plan"] = dict(
                intended_use=c["artifact"],
                verification=c["completion_evidence"],
                failure_condition="No addressed receipt",
                first_action=c["next_action"],
                subsequent_actions=["Read actual delivery receipt"],
                preconditions=[c["request"]],
            )
        proposal = structural.compiler.compile_intent(state, intent)
    else:
        normal = regular(state)
        cid, _, _ = base.selected(normal, args)
        if not normal["candidates"].get(cid, {}).get("dual"):
            return base.apply(w, rt, normal, args)
        proposal = base.compile_choice(normal, args)
    w._workflow_decision = state["decision_key"]
    try:
        receipt = activate(w, rt, state, proposal)
    finally:
        del w._workflow_decision
    if choice in {"KEEP", "ABSTAIN"} and receipt["status"] == choice:
        with w.store.lock():
            w.state = w.store.load()
            for seen in state["project_graph"].get("channel_requests", []):
                r = w.control().get("channel_requests", {}).get(seen["id"])
                if r and r["status"] == "pending":
                    r.update(
                        status="declined" if choice == "KEEP" else "deferred",
                        reason=args["reason"],
                        reevaluation=args["reevaluation"],
                    )
            w.store.save(w.state)
    return receipt


class Observer(base.Observer):
    def observe(self, outcome, facts):
        result = (outcome.get("response") or {}).get("result") or {}
        if result.get("channel_request") and result.get("delivered") is False:
            facts = {k: v for k, v in (facts or {}).items() if k != "work_event"}
        normal = super().observe(outcome, facts)
        if self.w.protocol()["terminal"]:
            return normal
        pending = [
            r
            for r in self.w.control().get("channel_requests", {}).values()
            if r["status"] == "pending"
        ]
        step = self.rt.opportunities
        seen = getattr(self, "_channel_seen", {})
        due = [r["id"] for r in pending if step - seen.get(r["id"], -20) >= 4]
        tool = (outcome.get("decision") or {}).get("action")
        reviewed = tool == "org_review_patch" and (outcome.get("response") or {}).get("ok")
        adopted = tool == "integrate_patch" and (outcome.get("response") or {}).get("ok")
        dual = (reviewed or adopted) and any(
            c.get("dual") for c in extra_candidates(self.w, self.rt, "O-FIXED", {}).values()
        )
        if due or dual:
            self._channel_seen = {**seen, **dict.fromkeys(due, step)}
            return {
                **(normal or {}),
                "coverage": (normal or {}).get("coverage")
                or self.envelope("worker channel or reviewed handover"),
                "workflow_event": {
                    "requests": due,
                    "reviewed_handover": bool(dual),
                    "opportunity": step,
                },
            }
        return normal
