"""Bind an organization choice to a public verification contract and one real worker opportunity."""

from copy import deepcopy
import json
from jsonschema import Draft202012Validator
from . import software_osa_evidence_v254_1 as prior
from . import software_osa_plan_v254_2 as baseline
from . import software_organization_patch_v247 as ctrl

snapshot = prior.snapshot
old = prior.old
OUTCOMES = (
    "expected_behavior",
    "wrong_value",
    "unexpected_exception",
    "not_executed",
    "environment_failure",
)
TEXT = {"type": "string", "minLength": 1}


def obj(**props):
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


def targets(state):
    rows = {}
    for package, work in state["obligation_graph"].items():
        for c in work.get("behavior_checks", []):
            ref = c.get("target_source")
            if ref and c.get("public_quote"):
                k = f"{package}/{c['requirement_id']}@{ref['object_id']}/{ref['version_id']}"
                rows[k] = dict(
                    package=package,
                    requirement=c["requirement_id"],
                    owner=work["owner"],
                    quote=c["public_quote"],
                    version=ref,
                )
    return rows


def public_state(w, rt, evidence, arm):
    s = prior.public_state(w, rt, evidence, arm)
    ob = w.contract_observer
    s["project_graph"]["decision_context"] = ob.context()
    return s


class Observer(prior.Observer):
    def __init__(self, *args):
        super().__init__(*args)
        self.pending_plans = {}
        self.known_before = {}
        self.used_by = {}
        self.integrations = {}
        self.patch_citations = {}
        self.addressed_reports = {}
        self.validations = {}

    def context(self):
        index = {}
        for seq, m in self.report_use.messages.items():
            index[f"msg:{seq}"] = dict(
                producer=m["producer"],
                recipient=m["recipient"],
                formed=m["formed"],
                delivered=True,
                explicit_reads=m["reads"],
                references=m["uses"],
                same_version_acceptances=m["same_version_accepted"],
                validated=self.validations.get(seq, []),
                integrated=self.integrations.get(seq, []),
                documented_uses=self.used_by.get(seq, []),
                recipient_prior_knowledge=self.known_before.get(seq, "unknown"),
                claims=m["claims"],
            )
        return dict(
            public_report_index=index,
            worker_lookup="Authorized recipient can use read_work_event(sequence). OSA receives public metadata only.",
            pending_plans=self.pending_plans.copy(),
            missing_history="unknown",
        )

    def report_by_id(self, seq, actor=None):
        """OSA sees source-bound metadata. Only the two parties may retrieve addressed text."""
        metadata = self.context()["public_report_index"].get(f"msg:{seq}")
        if metadata is None:
            raise KeyError(seq)
        if actor is None:
            return metadata
        if actor not in (metadata["producer"], metadata["recipient"]):
            raise PermissionError(actor)
        return {**metadata, "body": self.addressed_reports.get(seq)}

    def track_product(self, event):
        before = set(self.report_use.messages)
        super().track_product(event)
        r = (event.get("response") or {}).get("result") or {}
        for seq in self.report_use.messages.keys() - before:
            m = self.report_use.messages[seq]
            same = [
                c["receipt"]
                for c in m["claims"]
                if (m["recipient"], c["receipt"]) in self.report_use.receipts
            ]
            prior_reads = [
                n
                for n, x in self.report_use.messages.items()
                if n != seq
                and x["recipient"] == m["recipient"]
                and x["reads"]
                and x["reads"][0] < m["formed"]
                and any(
                    c["receipt"] == d["receipt"] and c["requirement"] == d["requirement"]
                    for c in m["claims"]
                    for d in x["claims"]
                )
            ]
            self.known_before[seq] = dict(
                status="same_evidence_previously_observed" if same or prior_reads else "unknown",
                own_receipts=same,
                earlier_messages=prior_reads,
            )
        actor = event.get("worker_id")
        decision = event.get("decision") or {}
        action = decision.get("action")
        if (event.get("response") or {}).get("ok"):
            if action == "send_message" and r.get("message_sequence") in self.report_use.messages:
                self.addressed_reports[r["message_sequence"]] = decision["arguments"]["body"]
            if action == "fix_patch" and r.get("patch_id"):
                self.patch_citations[r["patch_id"]] = [
                    seq
                    for seq, msg in self.report_use.messages.items()
                    if self.rt.opportunities in msg["same_version_accepted"]
                ]
            if action == "integrate_patch" and r.get("conflict_count") == 0:
                for seq in self.patch_citations.get(r.get("patch_id"), []):
                    self.integrations.setdefault(seq, []).append(
                        {
                            "patch": r["patch_id"],
                            "source": r.get("source_reference"),
                            "actor": actor,
                        }
                    )

        plan = self.pending_plans.pop(actor, None)
        if plan:
            op = (event.get("decision") or {}).get("action")
            self.record(
                "PLAN_OPPORTUNITY",
                plan_id=plan["plan_id"],
                actor=actor,
                actual_action=op,
                requested_action=plan["tool"],
                action_matched=op == plan["tool"],
                executed=bool((event.get("response") or {}).get("ok")),
                actual_test_execution=r.get("executed"),
                passed=r.get("passed"),
                report=r.get("report_id"),
                source=r.get("source_reference"),
                semantic_coverage="unknown",
            )

    def record(self, status, **data):
        super().record(status, **data)
        seq = data.get("sequence")
        if status == "VALIDATED":
            self.validations.setdefault(seq, []).append(
                {
                    "report": data.get("report"),
                    "binding": data.get("binding_sequence"),
                    "semantic_coverage": "unconfirmed",
                }
            )
        if status == "USED":
            self.used_by.setdefault(seq, []).append(data.get("command"))


def wire(state):
    w = baseline.wire(state)
    schema = w["tools"][0]["function"]["parameters"]
    schema["properties"]["work_plan"] = obj(
        target={"type": "string", "enum": list(targets(state))},
        first_actor=TEXT,
        first_tool={
            "type": "string",
            "enum": [
                "read_file",
                "search_repository",
                "run_tests",
                "run_patch_review_tests",
                "read_test_result",
                "read_work_event",
                "open_patch_review",
                "begin_work",
                "work_readiness",
            ],
        },
        first_action=TEXT,
        public_input=TEXT,
        expected_result=TEXT,
        competing_behavior=TEXT,
        outcome_actions=obj(**{k: TEXT for k in OUTCOMES}),
        expected_artifact=TEXT,
        recipient=TEXT,
        reevaluate_when=TEXT,
    )
    w["messages"][0]["content"] += (
        "\nUse the work_plan fields in the tool. Bind target to one listed package/requirement/version. "
        "Use its public example literally when available. Compare the expected return or expected exception to what the team's test actually asserts. "
        "For each possible outcome specify a concrete next action. An unexpected exception, an unexecuted test and an environment failure need distinct treatment. "
        "Do not turn infrastructure failure into code failure. KEEP and ABSTAIN assign the incumbent; CHANGE assigns the chosen candidate's producer. "
        "The named first actor will receive the plan and a real opportunity. Missing history is unknown."
    )
    return w


def intent(state, args):
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    p = args["work_plan"]
    t = targets(state)[p["target"]]
    c = state["candidates"].get(args["choice"])
    actor = c["producer"] if c else t["owner"]
    recipient = c["consumer"] if c else t["owner"]
    return compile_assignment(state, args, actor, recipient)


def compile_assignment(state, args, actor, recipient):
    p = args["work_plan"]
    t = targets(state)[p["target"]]
    c = state["candidates"].get(args["choice"])
    if (p["first_actor"], p["recipient"]) != (actor, recipient):
        raise ValueError("Plan roles do not match obligation or chosen candidate")
    if (
        c
        and not any(o.get("task") == t["package"] for o in c["operations"] if "task" in o)
        and any("task" in o for o in c["operations"])
    ):
        raise ValueError("Plan and selected package differ")
    translated = deepcopy(args)
    translated["work_plan"] = dict(
        intended_use=p["expected_artifact"],
        verification=p["expected_result"],
        failure_condition=json.dumps(p["outcome_actions"]),
        first_action=p["first_action"],
        subsequent_actions=[p["reevaluate_when"]],
        preconditions=[p["target"]],
    )
    return baseline.intent(state, translated)


def apply(world, rt, state, args):
    return dispatch(world, rt, state, args, intent(state, args))


def dispatch(world, rt, state, args, normalized):
    key = state["decision_key"]
    p = args["work_plan"]
    actor = p["first_actor"]
    pid = ctrl.sha([key, args])

    def existing():
        job = world.control().get("verification_jobs", {}).get(key)
        if job and job["plan_id"] != pid:
            raise ValueError("Conflicting plan replay")
        return job

    with world.store.lock():
        world.state = world.store.load()
        job = existing()
        if job:
            if job["status"] != "sent":
                raise ValueError("Plan delivery unresolved")
            return world.control()["receipts"][key]
        if (
            actor in rt.stopped
            or actor in rt.work_ended
            or actor in world.contract_observer.pending_plans
        ):
            raise ValueError("Worker unavailable or has a pending plan")
        if args["choice"] in ("KEEP", "ABSTAIN"):
            turn = ctrl.op("TURN", member=actor)
            ctrl.validate(
                world,
                rt,
                state["condition"],
                ctrl.candidate([turn], actor, actor, "verification opportunity"),
            )
    adapted = {**normalized, "choice": args["choice"], "reason": args["reason"]}
    adapted.pop("decision")
    receipt = prior.apply(world, rt, state, adapted)
    if receipt["status"] not in ("KEEP", "ABSTAIN", "CHANGE"):
        return receipt
    with world.store.lock():
        world.state = world.store.load()
        if existing():
            raise ValueError("Plan dispatch already claimed")
        if actor not in world.control()["priority"]:
            world.control()["priority"].append(actor)
        world.control().setdefault("verification_jobs", {})[key] = dict(
            plan_id=pid, status="sending"
        )
        world.store.save(world.state)
    rt.policies[actor].conversation.send_message(
        "Verification work order " + pid + "\n" + json.dumps(p, ensure_ascii=False)
    )
    with world.store.lock():
        world.state = world.store.load()
        world.control()["verification_jobs"][key]["status"] = "sent"
        world.store.save(world.state)
    world.contract_observer.pending_plans[actor] = dict(
        plan_id=pid, tool=p["first_tool"], target=p["target"]
    )
    world.contract_observer.record(
        "PLAN_SENT", plan_id=pid, decision_key=key, choice=args["choice"], actor=actor, plan=p
    )
    return receipt
