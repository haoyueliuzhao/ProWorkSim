"""Versioned public work contracts for Coverage-v2. All evidence checks are observational."""

import json
from . import software_osa_yield_v250 as previous
from . import software_organization_patch_v247 as controller
from .software_organization_intent_v248_8 import snapshot

old = previous.old
FIELDS = {
    "requirement_challenger": ("constraint", "alternative", "check"),
    "entrypoint_reviewer": ("entrypoint", "code_location", "reproduction"),
    "independent_test_designer": ("input", "expected", "discriminating_check"),
    "regression_auditor": ("prior_behavior", "input", "observed"),
    "diagnose": ("location", "hypothesis", "check"),
    "verify": ("input", "expected", "observed"),
}
TESTS = {"run_tests", "run_patch_review_tests"}


class Progress(previous.Progress):
    def __init__(self):
        super().__init__()
        self.transitions = {"activity": 0, "information_gain": 0, "engineering_progress": 0}
        self.checks = {}

    def observe(self, step, event):
        action = (event.get("decision") or {}).get("action")
        if action:
            self.transitions["activity"] += 1
        last = self.last_progress
        super().observe(step, event)
        result = (event.get("response") or {}).get("result") or {}
        if action in TESTS and not result.get("command_executed", True):
            self.last_progress = last
        if self.last_progress != last:
            info = action == "record_public_check"
            self.transitions["information_gain" if info else "engineering_progress"] += 1
            if info:
                self.checks[result["requirement_id"]] = {
                    k: result.get(k)
                    for k in (
                        "test_sequence",
                        "binding_sequence",
                        "source_reference",
                        "files_sha256",
                        "passed",
                        "semantic_coverage",
                    )
                }

    def public(self, step):
        return {
            **super().public(step),
            "transition_counts": self.transitions.copy(),
            "opportunities_since_effective_progress": step - self.last_progress,
        }


def public_state(world, runtime, evidence, arm):
    state = previous.public_state(world, runtime, evidence, arm)
    observer = world.contract_observer
    graph = state["organization_graph"]
    for task, ob in state["obligation_graph"].items():
        owner = graph["work"][task]["owner"]
        # Only identity metadata is exposed; private source contents stay in the workspace.
        version = world.org_current_identity(owner)
        for behavior in ob["behavior_checks"]:
            check = observer.progress.checks.get(behavior["requirement_id"])
            behavior.update(
                target_source=version["source_reference"],
                check=check,
                verification_status=(
                    "unknown"
                    if not check
                    else "previous_version"
                    if check["source_reference"] != version["source_reference"]
                    else "execution_recorded_semantic_coverage_unconfirmed"
                ),
            )
    for c in list(state["candidates"].values()):
        if any(op.get("role") == "independent_test_designer" for op in c["operations"]):
            ops = [
                {**op, "role": "regression_auditor"}
                if op.get("role") == "independent_test_designer"
                else op
                for op in c["operations"]
            ]
            candidate = {
                **c,
                "operations": ops,
                "artifact": "compatibility check on the identified candidate and its execution receipt",
            }
            if controller.allowed(world, runtime, arm, candidate):
                state["candidates"][controller.sha(ops)[:16]] = candidate
    # A downstream owner may propose coordination for different open sibling work.
    # The controller checks for cycles, conflicts, live membership and available turns.
    for parent in graph["work"].values():
        for downstream in parent["children"]:
            for upstream in parent["children"]:
                work = graph["work"][downstream]
                producer = graph["work"][upstream]["owner"]
                consumer = work["owner"]
                if (
                    producer == consumer
                    or downstream not in state["obligation_graph"]
                    or upstream not in state["obligation_graph"]
                    or upstream in work["dependencies"]
                ):
                    continue
                ops = [
                    controller.op("DEPEND", member=consumer, task=downstream, upstream=upstream),
                    controller.op("LINK", member=producer, peer=consumer, task=upstream),
                    controller.op("TURN", member=producer),
                ]
                option = controller.candidate(
                    ops, producer, consumer, "versioned upstream artifact"
                )
                if controller.allowed(world, runtime, arm, option):
                    option.update(
                        base_version=graph["version"],
                        target_version=graph["version"] + len(ops),
                        reserved_worker_actions=[producer],
                    )
                    state["candidates"][controller.sha(ops)[:16]] = option
    exclusions = {}
    for key, c in controller.menu(graph, arm).items():
        if key not in state["candidates"]:
            try:
                controller.validate(world, runtime, arm, c)
            except ValueError as error:
                exclusions[key] = str(error)
    for key, c in list(state["candidates"].items()):
        ops = c["operations"]
        pause = next((op for op in ops if op["operation"] == "PAUSE"), None)
        if pause and (
            pause["member"] in world.dynamic()["active_work"]
            or any(
                member == pause["member"] and task in state["obligation_graph"]
                for task, member, _ in graph["roles"].values()
            )
        ):
            exclusions[key] = "Unfinished active work or scoped duty before pause"
            del state["candidates"][key]
            continue
        role_op = next((o for o in ops if o.get("role") in FIELDS), None)
        if not role_op:
            continue
        task = role_op["task"]
        last = observer.progress.last_progress
        signature = controller.sha(
            [
                ops,
                graph["work"][task],
                graph["members"],
                last,
                evidence.get("incident", {}).get("id"),
            ]
        )
        if signature in observer.used:
            exclusions[key] = "Same assignment without new effective evidence"
            del state["candidates"][key]
            continue
        c["evidence_signature"] = signature
        c["role_product"] = {
            "role": role_op["role"],
            "work_package": task,
            "requirements": graph["work"][task].get("requirement_refs", graph["work"][task]["scope"]),
            "fields": FIELDS[role_op["role"]],
            "producer": c["producer"],
            "recipient": c["consumer"],
        }
    observer.record(
        "CANDIDATE_MENU",
        decision_key=state["decision_key"],
        offered={
            key: [o["dimension"] for o in c["operations"]] for key, c in state["candidates"].items()
        },
        excluded=exclusions,
    )
    return state


def wire(state):
    return previous.wire(state)


def apply(world, runtime, state, arguments):
    rec = old.current.apply(world, runtime, state, arguments)
    if rec["status"] == "CHANGE":
        candidate = next(
            c for c in state["candidates"].values() if c["operations"] == rec["completed"]
        )
        world.contract_observer.activate(rec, candidate)
    return rec


class Observer(previous.Observer):
    def __init__(self, *args):
        super().__init__(*args)
        self.progress = Progress()
        self.contracts = {}
        self.used = set()
        self.receipts = {}
        self.messages = {}
        self.adoptions = {}
        self.test_events = {}

    def attach(self, world, *args):
        super().attach(world, *args)
        world.contract_observer = self
        if self.condition == "coverage":
            world.additional_scoped_roles.add("regression_auditor")

    def feedback(self, facts, receipt, proposal):
        if self.condition != "coverage":
            return
        if receipt["status"] in {"CHANGE", "KEEP", "ABSTAIN"}:
            self.record("ASSESSED", decision=receipt["status"], opportunity=self.rt.opportunities)
            incident = facts.get("incident", {}).get("id")
            if incident in self.pending:
                self.ack([self.pending.pop(incident)], receipt)
        else:
            self.record("PENDING", reason=receipt["status"], opportunity=self.rt.opportunities)

    def activate(self, rec, candidate):
        key = rec["key"]
        self.record(
            "ACTIVATED",
            decision_key=key,
            operations=rec["completed"],
            opportunity=self.rt.opportunities,
        )
        c = candidate.get("role_product")
        if not c or key in self.contracts:
            return
        self.used.add(candidate["evidence_signature"])
        actor = c["producer"]
        target = self.w.org_current_identity(actor)["source_reference"]
        published = [
            patch
            for patch in self.w._software()["patches"].values()
            if c["work_package"] in patch["task_ids"] and patch["author"] == c["recipient"]
        ]
        patch = max(published, key=lambda x: int(x["patch_id"].split("-")[1]), default=None)
        contract = {
            **c,
            "decision_key": key,
            "target": patch["source_reference"] if patch else target,
            "target_patch": patch["patch_id"] if patch else None,
        }
        self.contracts[key] = contract
        self.record("PRODUCT_EXPECTED", **contract)
        self.rt.policies[actor].conversation.send_message(
            "For this assignment you may send your evidence via send_message to the listed recipient "
            "with task_id equal to work_package. For a traceable report use a JSON body containing "
            "decision_key, requirement_id, evidence_id (actual command_id or report_id from your own "
            "read or test at target), and the listed nonempty text fields. A regression verdict needs an "
            "executed test. Independent test design may cite a source read. Normal work and delivery remain available. "
            + json.dumps(contract)
        )
        self.rt.policies[c["recipient"]].conversation.send_message(self.recipient_guidance())

    def recipient_guidance(self):
        return (
            "If you actually use a structured evidence message, you may reply to its producer for the same task "
            "with JSON containing uses_message (sequence), decision_key, and action_id of your own subsequent "
            "successful edit or test that used it. Acknowledgment alone is not adoption."
        )

    def track_product(self, event):
        reply = event.get("response") or {}
        if not reply.get("ok"):
            return
        actor = event.get("worker_id")
        dec = event.get("decision") or {}
        op = dec.get("action")
        r = reply.get("result") or {}
        step = self.rt.opportunities
        source = r.get("source_reference")
        executed = op in TESTS and r.get("executed") and r.get("command_executed", True)
        if source and (executed or op in old.EDITS or op == "read_file"):
            for ident in (reply.get("command_id"), r.get("report_id")):
                if ident:
                    self.receipts[(actor, ident)] = (source, op, step)
        if op == "read_work_event":
            seq = r.get("sequence")
            if seq in self.messages:
                c = self.messages[seq][0]
                if actor == c["recipient"]:
                    self.record(
                        "ARTIFACT_READ",
                        decision_key=c["decision_key"],
                        sequence=seq,
                        opportunity=step,
                    )
        if executed and r.get("passed") is True and (r.get("report_event") or {}).get("sequence"):
            self.test_events[(actor, r["report_event"]["sequence"])] = (
                step,
                source,
                r["report_id"],
            )
        if op == "record_public_check" and r.get("executed") and r.get("passed") is True:
            test = self.test_events.get((actor, r.get("test_sequence")))
            for seq, (c, adopted_source, requirement, when) in self.adoptions.items():
                if (
                    test
                    and test[0] > when
                    and actor == c["recipient"]
                    and source == adopted_source == test[1]
                    and r.get("requirement_id") == requirement
                ):
                    self.record(
                        "VALIDATED",
                        decision_key=c["decision_key"],
                        sequence=seq,
                        opportunity=step,
                        report=test[2],
                        binding_sequence=r.get("binding_sequence"),
                        scope="same-requirement and version; semantic impact requires review",
                    )
        if op != "send_message" or not r.get("message_sequence"):
            return
        args = dec.get("arguments") or {}
        try:
            body = json.loads(args.get("body", ""))
        except (ValueError, TypeError):
            return
        if not isinstance(body, dict) or not isinstance(body.get("decision_key"), str):
            return
        c = self.contracts.get(body["decision_key"])
        if not c or r.get("task_id") != c["work_package"]:
            return
        seq = r["message_sequence"]
        used = body.get("uses_message")
        if isinstance(used, int) and used in self.messages and self.messages[used][0] == c:
            act = self.receipts.get((actor, str(body.get("action_id", ""))))
            if (
                actor == c["recipient"]
                and r["recipient"] == c["producer"]
                and act
                and act[2] > self.messages[used][1]
                and act[1] in (old.EDITS | TESTS)
            ):
                self.adoptions[used] = (c, act[0], self.messages[used][2], step)
                self.record(
                    "ADOPTED",
                    decision_key=c["decision_key"],
                    sequence=used,
                    opportunity=step,
                    action_id=body["action_id"],
                    scope="explicit use linked to real action",
                )
            return
        ev = self.receipts.get((actor, str(body.get("evidence_id", ""))))
        if (
            actor == c["producer"]
            and r["recipient"] == c["recipient"]
            and ev
            and ev[0] == c["target"]
            and body.get("requirement_id") in c["requirements"]
            and ev[1] in (TESTS | {"read_file"})
            and (c["role"] not in {"regression_auditor", "verify"} or ev[1] in TESTS)
            and all(isinstance(body.get(k), str) and body[k].strip() for k in c["fields"])
        ):
            self.messages[seq] = (c, step, body["requirement_id"])
            self.record(
                "ARTIFACT_PRODUCED",
                decision_key=c["decision_key"],
                sequence=seq,
                opportunity=step,
                evidence_id=body["evidence_id"],
                requirement_id=body["requirement_id"],
                scope="source-bound report; substantive novelty requires review",
            )
