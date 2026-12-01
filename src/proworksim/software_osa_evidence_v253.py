"""Coverage-v3: public, scoped decision evidence and passive references to delivered reports."""

from collections import Counter
import json
import re
from jsonschema import Draft202012Validator
from . import software_osa_contract_v251 as v2
from . import software_organization_patch_v247 as ctrl

old = v2.old
snapshot = v2.snapshot
PROMPT = """You are the team's independent organization strategist. Workers implement, test and submit. Your decision is about the arrangement of their work.
1. Start with a named public obligation and its target version. Say what has actually been observed, what remains uncertain, and what the current owner can already do. Read the earlier assignment, delivery and use receipts. An activity gap or absent receipt alone does not establish an engineering failure.
2. Compare KEEP with one executable alternative. What question would a different worker answer independently? Which user behavior, dependency, conflicting patch or delivery step would their result change? Check who can access the target and do the work, and who would use the result. If the same work is pending, let it finish unless its scope, evidence or responsibility has changed. If a candidate is already working, protect its exact version and leave enough time to deliver. ABSTAIN when missing evidence prevents a decision.
3. The menu defines what is executable. D0 changes membership, D1 duties, D2 package ownership or partition, D3 collaboration, D4 dependency coordination, D5 verification, D6 integration, D7 scheduling. Select a whole candidate only when its expected benefit exceeds coordination cost. Evidence of a gap does not force a change.
4. Send exactly one activate_organization call. 'choice' is KEEP, ABSTAIN, or the offered candidate ID. Use only declared fields. For a candidate include change_plan with the concrete action, recipient use, verification and failure condition. For KEEP or ABSTAIN omit change_plan. Cite visible evidence keys. No worker private text or official grader results are available."""


def wire(state):
    req = v2.wire(state)
    req["messages"][0]["content"] = PROMPT
    schema = req["tools"][0]["function"]["parameters"]
    props = schema["properties"]
    decision = props.pop("decision")
    props["choice"] = {"type": "string", "enum": ["KEEP", "ABSTAIN", *state["candidates"]]}
    props["reason"] = decision["properties"]["reason"]
    schema["required"] = [x for x in schema["required"] if x != "decision"] + ["choice", "reason"]
    return req


def intent(state, arguments):
    schema = wire(state)["tools"][0]["function"]["parameters"]
    Draft202012Validator(schema).validate(arguments)
    proposal = dict(arguments)
    choice = proposal.pop("choice")
    changing = choice in state["candidates"]
    if changing and "change_plan" not in proposal:
        raise ValueError("Selected organization change requires change_plan")
    if not changing:
        proposal.pop("change_plan", None)
    proposal["decision"] = dict(
        action="CHANGE" if changing else choice,
        candidate_id=choice if changing else "none",
        reason=proposal.pop("reason"),
    )
    return proposal


def signature(world, state, candidate):
    tasks = sorted(
        {
            op["task"]
            for op in candidate["operations"]
            if op.get("task") in state["organization_graph"]["work"]
        }
    )
    facts = state["project_graph"]
    incident = facts.get("incident", {})
    scopes = []
    for t in tasks:
        work = state["organization_graph"]["work"][t]
        checks = state["obligation_graph"].get(t, {}).get("behavior_checks", [])
        target = checks[0]["target_source"] if checks else None
        scopes.append(
            [
                t,
                work,
                target,
                world.contract_observer.latest.get(t),
                incident if incident.get("package") == t else None,
            ]
        )
    participants = {
        op[k] for op in candidate["operations"] for k in ("member", "peer", "successor") if k in op
    }
    members = state["organization_graph"]["members"]
    return ctrl.sha([candidate["operations"], scopes, {m: members.get(m) for m in participants}])


def public_state(w, rt, evidence, arm):
    state = v2.public_state(w, rt, evidence, arm)
    obs = w.contract_observer
    work_evidence = {}
    for task, obligation in state["obligation_graph"].items():
        owner = state["organization_graph"]["work"][task]["owner"]
        target = w.org_current_identity(owner)["source_reference"]
        published = [
            {"id": patch["patch_id"], "version": patch["source_reference"]}
            for patch in w._software()["patches"].values()
            if task in patch["task_ids"]
        ]
        latest = obs.latest.get(task) or {}
        work_evidence[task] = dict(
            owner=owner,
            target=target,
            latest_public_patch=published[-1:] or [],
            latest_observed=latest,
            observed_on_target=bool(latest and latest.get("source") == target),
            requirements=obligation["requirement_refs"],
            official_correctness="unknown",
            question="Can this owner finish and submit with current evidence? Identify one missing check before changing duties.",
        )
    keys = {cid: signature(w, state, c) for cid, c in state["candidates"].items()}
    # This annotation preserves the exact same menu as v2 on the same state.
    state["project_graph"] = {
        **state["project_graph"],
        "work_review": {
            "packages": work_evidence,
            "prior_decisions": obs.history[-6:],
            "latest_scoped_receipts": dict(obs.latest),
            "report_status": list(obs.report_status.values())[-10:],
            "unchanged_assignments": [cid for cid, k in keys.items() if k in obs.applied],
            "recipient_prior_knowledge": "unknown unless independently evidenced",
            "limits": "Receipt metadata only. Reading is not use. Public success is not official correctness.",
        },
    }
    return state


def apply(w, rt, state, args):
    proposal = intent(state, args)
    cid = proposal["decision"]["candidate_id"]
    if cid != "none":
        sig = signature(w, state, state["candidates"][cid])
        if sig in w.contract_observer.applied:
            raise ValueError(
                "Repeated assignment without a change in scoped evidence or obligations"
            )
    result = v2.apply(w, rt, state, proposal)
    if result["status"] == "CHANGE":
        w.contract_observer.applied.add(sig)
    return result


class Observer(v2.Observer):
    def __init__(self, *args):
        super().__init__(*args)
        self.history = []
        self.latest = {}
        self.report_status = {}
        self.applied = set()
        self.passive_reads = set()
        self.last_review = {}

    def observe(self, outcome, facts):
        result = super().observe(outcome, facts)
        if self.condition != "coverage" or not result:
            return result
        graph = ctrl.snapshot(self.w)
        task = (
            (facts.get("incident") or {}).get("package")
            or (facts.get("work_event") or {}).get("task")
            or self.w.dynamic()["active_work"].get(outcome.get("worker_id"))
        )
        if task not in graph["work"]:
            leaves = [
                t for t, w in graph["work"].items() if not w["completed"] and not w["children"]
            ]
            if len(leaves) != 1:
                return result
            task = leaves[0]
        work = graph["work"][task]
        error = (outcome.get("response") or {}).get("error") or {}
        key = ctrl.sha(
            [
                work,
                self.w.org_current_identity(work["owner"])["source_reference"],
                facts.get("incident"),
                facts.get("work_event"),
                self.latest.get(task),
                error.get("rejection") if isinstance(error, dict) else None,
            ]
        )
        if self.last_review.get(task) == key:
            self.record("SCOPED_REVIEW_COALESCED", task=task, opportunity=self.rt.opportunities)
            return {}
        self.last_review[task] = key
        return result

    def feedback(self, facts, receipt, proposal):
        super().feedback(facts, receipt, proposal)
        self.history.append(
            dict(
                step=self.rt.opportunities,
                decision=receipt["status"],
                operations=receipt.get("completed", []),
                reason=str(receipt.get("error", "")).splitlines()[:1],
            )
        )

    def record(self, status, **data):
        super().record(status, **data)
        if status in {"ARTIFACT_PRODUCED", "ARTIFACT_READ", "ADOPTED", "VALIDATED", "USED"}:
            seq = data["sequence"]
            c = self.contracts[data["decision_key"]]
            self.report_status[seq] = dict(
                product_id=f"msg:{seq}",
                state=status,
                task=c["work_package"],
                source=c["target"],
                producer=c["producer"],
                consumer=c["recipient"],
                requirement=data.get("requirement_id")
                or self.report_status.get(seq, {}).get("requirement"),
            )
            if status == "ARTIFACT_PRODUCED":
                super().record("DELIVERED", **data)
            self.latest[c["work_package"]] = {
                "product": f"msg:{seq}",
                "state": status,
                "version": c["target"],
            }

    def recipient_guidance(self):
        return (
            "If you actually use an evidence report, cite msg:<message_sequence> naturally in your "
            "work note, fixed patch description or submission. No separate acknowledgment is needed."
        )

    def track_product(self, o):
        super().track_product(o)
        dec = o.get("decision") or {}
        reply = o.get("response") or {}
        if not reply.get("ok"):
            return
        actor = o.get("worker_id")
        op = dec.get("action")
        args = dec.get("arguments") or {}
        r = reply.get("result") or {}
        t = args.get("task_id") or self.w.dynamic()["active_work"].get(actor)
        if t and op in {
            "complete_work",
            "integrate_patch",
            "fix_patch",
            "record_public_check",
            "run_tests",
            "run_patch_review_tests",
        }:
            self.latest[t] = {
                "operation": op,
                "source": r.get("source_reference"),
                "patch": r.get("patch_id"),
                "binding": r.get("binding_sequence"),
                "executed": r.get("executed"),
                "passed": r.get("passed"),
                "selection": (r.get("selection_normalization") or {}).get("executed"),
            }
        if op == "read_work_event" and r.get("sequence") in self.messages:
            seq = r["sequence"]
            if self.messages[seq][0]["recipient"] == actor:
                self.passive_reads.add(seq)
        if op not in {"work_note", "fix_patch", "submit_integration"}:
            return
        text = " ".join(
            x
            for x in (args.get("message"), args.get("text"), args.get("body"))
            if isinstance(x, str)
        )
        for seq in set(int(x) for x in re.findall(r"(?<!\w)msg:(\d+)\b", text)):
            if seq not in self.messages:
                continue
            c, _, req = self.messages[seq]
            if c["recipient"] != actor:
                continue
            self.record(
                "USED",
                decision_key=c["decision_key"],
                sequence=seq,
                opportunity=self.rt.opportunities,
                action=op,
                command=reply.get("command_id"),
            )
            if op in {"fix_patch", "submit_integration"} and r.get("source_reference"):
                self.adoptions[seq] = (c, r["source_reference"], req, self.rt.opportunities)
                self.record(
                    "ADOPTED",
                    decision_key=c["decision_key"],
                    sequence=seq,
                    opportunity=self.rt.opportunities,
                    action=op,
                    command=reply.get("command_id"),
                    scope="explicit reference in successful fixed or delivered work",
                )


class PrefixObserver(Observer):
    """Prospective state selection. A task label alone never qualifies a branch."""

    def attach(self, world, *args):
        super().attach(world, *args)
        self.test_history = {}
        world.additional_scoped_roles = set(old.ROLES) | {"regression_auditor"}

    def observe(self, outcome, facts):
        step = self.rt.opportunities
        self.prefix_events.append(outcome)
        self.progress.observe(step, outcome)
        if self.w.protocol()["terminal"] or step < 2:
            return {}
        category = self.task["stratum"]
        reply = outcome.get("response") or {}
        r = reply.get("result") or {}
        a = (outcome.get("decision") or {}).get("action")
        incident = facts.get("incident", {})
        target = incident.get("package")
        proof = None
        if category == "A1" and incident.get("receipts") and len(set(incident["receipts"])) >= 2:
            proof = {"incident": incident}
        if category == "A2":
            for t in self.w.dynamic()["work"]:
                for u in self.w._task(t)["depends_on"]:
                    if not self.w._completion_current(t) and not self.w._completion_current(u):
                        patches = [
                            p["patch_id"]
                            for p in self.w._software()["patches"].values()
                            if u in p["task_ids"]
                        ]
                        if patches and self.w._task(u)["owner"] != self.w._task(t)["owner"]:
                            proof = dict(downstream=t, upstream=u, available_patches=patches)
                            target = t
        if (
            category == "A3"
            and a == "integrate_patch"
            and reply.get("ok")
            and r.get("conflict_count", 0) > 0
        ):
            target = self.w.dynamic()["active_work"].get(outcome["worker_id"])
            if target:
                proof = dict(
                    task=target,
                    patch=r["patch_id"],
                    conflicts=r["conflicts"],
                    version=r["source_reference"],
                )
        if category == "A4" and self.progress.last_edit == step and reply.get("ok"):
            target = self.w.dynamic()["active_work"].get(outcome["worker_id"])
            if target and self.w.dynamic()["work"][target]["scope"]:
                proof = dict(
                    task=target,
                    new_version=r.get("source_reference"),
                    unverified_scope=self.w.dynamic()["work"][target]["scope"],
                )
        if (
            category == "normal"
            and step >= 8
            and not incident
            and (
                self.progress.last_edit == step
                or (a == "run_tests" and r.get("executed") and r.get("passed") is True)
            )
        ):
            proof = dict(ordinary_work=a, source_reference=r.get("source_reference"))
        if not proof:
            return {}
        evidence = {
            **facts,
            "coverage": self.envelope("prospective " + category + " opportunity"),
            "admission": proof,
        }
        state = v2.public_state(self.w, self.rt, evidence, "O-DYNAMIC")
        menu = {
            k: [op["operation"] for op in c["operations"]] for k, c in state["candidates"].items()
        }
        offered = set(x for ops in menu.values() for x in ops)
        allowed = (
            "JOIN" in offered if self.task["initial"] == 2 else bool(offered & {"PAUSE", "RETIRE"})
        )
        if self.task.get("membership_probe") and not allowed:
            return {}
        if category == "A2" and "DEPEND" not in offered:
            return {}
        if category == "A3" and "INTEGRATE" not in offered:
            return {}
        self.record("QUALIFIED_MENU", category=category, offered=menu, opportunity=step)
        self.qualified = True
        return evidence
