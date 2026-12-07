"""Public, prefix-only coverage observations for the OSA development comparison."""

from collections import Counter, defaultdict
from copy import deepcopy
from . import software_organization_intent_v248_8 as current
from . import software_organization_patch_v247 as controller

ROLES = {
    "requirement_challenger": "cited public requirement, competing interpretation and discriminating check",
    "entrypoint_reviewer": "public user entrypoint and call path, with a reproducible check",
    "independent_test_designer": "version-bound independent boundary/regression test and its observed result",
}
WORK = {
    "fix_patch",
    "complete_work",
    "complete_evidence",
    "handoff_patch",
    "integrate_patch",
    "submit_integration",
}
EDITS = {"replace_file", "write_file", "create_file", "delete_file", "rename_file"}
READS = {"read_file", "search_file", "search_repository", "list_files"}


class Progress:
    def __init__(self):
        self.counts = defaultdict(Counter)
        self.reads = set()
        self.seen = set()
        self.last_progress = 0
        self.last_edit = None
        self.last_test = None
        self.first_edit = None

    def restore_checkpoint(self, fields):
        # SDK checkpoints preserve mapping contents but omit their default factories.
        state = deepcopy(fields)
        state["counts"] = defaultdict(
            Counter, {actor: Counter(values) for actor, values in state["counts"].items()}
        )
        vars(self).update(state)

    def observe(self, step, event):
        actor = event.get("worker_id")
        d, reply = event.get("decision") or {}, event.get("response") or {}
        op = d.get("action")
        if not actor:
            return
        counts = self.counts[actor]
        counts["opportunities"] += 1
        if not op:
            return
        if not reply.get("ok"):
            counts["rejected"] += 1
            return
        result = reply.get("result") or {}
        ref = result.get("source_reference") or {}
        identity = (ref.get("object_id"), ref.get("version_id"))
        if op in READS:
            # Only counts leave the observer; private paths, queries and contents stay local.
            args = d.get("arguments") or {}
            key = (actor, identity, op, controller.sha(args))
            if key not in self.reads:
                self.reads.add(key)
                counts["distinct_read_requests"] += 1
                self.last_progress = step
            else:
                counts["repeated_read_requests"] += 1
        elif op in EDITS and all(identity):
            key = (actor, "edit", identity)
            if key not in self.seen:
                self.seen.add(key)
                self.last_edit = step
                self.first_edit = self.first_edit or step
                counts["changed_versions"] += 1
                self.last_progress = step
        elif op == "run_tests" and result.get("executed"):
            key = (
                actor,
                "test",
                identity,
                controller.sha(
                    (result.get("selection_normalization") or {}).get("executed")
                    or result.get("public_test_selection")
                ),
                result.get("passed"),
            )
            self.last_test = step
            counts["executed_tests"] += 1
            if key not in self.seen:
                self.seen.add(key)
                self.last_progress = step
        elif op in WORK:
            counts[op] += 1
            self.last_progress = step

    def public(self, step):
        return {
            "step": step,
            "opportunities_since_distinct_activity": step - self.last_progress,
            "last_changed_version_step": self.last_edit,
            "last_test_step": self.last_test,
            "members": {m: dict(v) for m, v in self.counts.items()},
            "interpretation": "Activity proxies only. Reading a new query does not establish a correct diagnosis. Executed checks do not establish issue coverage.",
        }


def public_state(w, rt, evidence, arm):
    state = controller.public_state(w, rt, evidence, arm)
    for tid, obligation in state["obligation_graph"].items():
        obligation.update(
            expected_product="work-package result with evidence",
            requirement_refs=state["organization_graph"]["work"][tid]["scope"],
            satisfaction="open",
            readiness="unknown",
            evidence_refs=list(evidence),
        )
    for tid, work in state["organization_graph"]["work"].items():
        if work["completed"] or work["children"]:
            continue
        for peer, status in state["organization_graph"]["members"].items():
            if status != "live" or peer == work["owner"]:
                continue
            for role, product in ROLES.items():
                if [tid, peer, role] in state["organization_graph"]["roles"].values():
                    continue
                ops = [
                    controller.op("ROLE", member=peer, task=tid, role=role),
                    controller.op("LINK", member=peer, peer=work["owner"], task=tid),
                    controller.op("TURN", member=peer),
                ]
                cand = controller.candidate(ops, peer, work["owner"], product)
                if controller.allowed(w, rt, arm, cand):
                    v = state["organization_graph"]["version"]
                    cand.update(
                        base_version=v, target_version=v + len(ops), reserved_worker_actions=[peer]
                    )
                    state["candidates"][controller.sha(ops)[:16]] = cand
    return state


def wire(state):
    req = current.wire(state)
    req["messages"][0]["content"] += (
        "\nAssess four independent questions: public engineering facts and unknowns; user entrypoint and "
        "requirement coverage; overlap, waiting and load; expected benefit versus KEEP. A1-A5 are optional. "
        "Issue quotes establish what the user said; worker interpretations remain hypotheses. An executed test "
        "is not proof it covers a requirement. Consider version, requirement, entrypoint, boundary, regression "
        "and discriminating checks. For CHANGE specify producer, recipient, exact accessible candidate or public "
        "baseline, evidence and adoption. Independent work is optional and adds no delivery prerequisite. "
        "Specify a concrete next observation and responsible member. Never infer failure from absence of a trace."
    )
    return req


apply = current.apply
snapshot = current.snapshot


class PairObserver:
    def __init__(self, checkpoint, condition, stall_gap):
        self.checkpoint = checkpoint
        self.condition = condition
        self.stall_gap = stall_gap
        self.qualified = False
        self.progress = Progress()
        self.pending = {}
        self.follow = None
        self.triggered = set()
        self.prefix_events = []

    def attach(self, world, runtime, task, out, signals, public_task):
        self.w, self.rt, self.out, self.signals, self.task = world, runtime, out, signals, task
        self.issue = public_task["problem_statement"]
        if self.condition == "coverage":
            world.additional_scoped_roles = set(ROLES)
            # Original observer detects a node and immediately calls decided. Defer acknowledgment.
            self.ack = signals.graph.decided

            def pending(nodes, receipt):
                for n in nodes:
                    self.pending[n["id"]] = n

            signals.graph.decided = pending

    def record(self, status, **data):
        import json

        with (self.out / "coverage-lifecycle.jsonl").open("a") as f:
            f.write(json.dumps(dict(status=status, **data)) + "\n")

    def envelope(self, reason):
        return {
            "reason": reason,
            "issue": self.issue,
            "requirement_sources": self.task["requirements"],
            "verification_types": [
                "version",
                "requirement",
                "entrypoint",
                "boundary",
                "regression",
                "discriminating",
            ],
            "coverage": "Unknown until a concrete public check binds behavior, candidate version and expected result.",
            "activity": self.progress.public(self.rt.opportunities),
        }

    def checkpoint_state(self, facts):
        return {"evidence": facts, "prefix_events": self.prefix_events}

    def resume(self, facts):
        from .software_sdk_resume_v203_3_4 import read

        saved = read(self.checkpoint)[0]["control_state"]
        if saved["evidence"] != facts:
            raise ValueError("Checkpoint opportunity evidence mismatch")
        for ordinal, outcome in enumerate(saved["prefix_events"], 1):
            self.progress.observe(ordinal, outcome)
            # The common prefix ends at its first edit; recover local pre-edit test receipts.
            self.signals.graph.observe(ordinal, outcome, "work_root")

        if self.condition == "current":
            return (
                {k: v for k, v in facts.items() if k in {"incident", "work_event", "test"}}
                if ("incident" in facts or "work_event" in facts)
                else {}
            )
        self.record("DETECTED", trigger="shared_checkpoint", opportunity=self.rt.opportunities)
        self.record("PENDING", trigger="shared_checkpoint", opportunity=self.rt.opportunities)
        return facts

    def feedback(self, facts, receipt, proposal):
        if self.condition != "coverage":
            return
        status = receipt["status"]
        if status not in {"CHANGE", "KEEP", "ABSTAIN"}:
            self.record("PENDING", reason=status, opportunity=self.rt.opportunities)
            return
        self.record("ASSESSED", decision=status, opportunity=self.rt.opportunities)
        incident = facts.get("incident", {}).get("id")
        if incident in self.pending:
            self.ack([self.pending.pop(incident)], receipt)
        if status == "CHANGE":
            self.record(
                "ACTIVATED", operations=receipt["completed"], opportunity=self.rt.opportunities
            )
        intent = proposal.get("request", proposal)
        if not isinstance(intent, dict):
            intent = {}
        self.follow = dict(
            opportunity=self.rt.opportunities,
            expected=intent.get("reevaluation", {}),
            producers=[
                o["member"] for o in receipt.get("completed", []) if o["operation"] == "TURN"
            ],
        )
        self.record("REEVALUATION_REQUESTED", **self.follow)

    def observe(self, outcome, facts):
        step = self.rt.opportunities
        self.progress.observe(step, outcome)
        if self.condition == "prefix":
            self.prefix_events.append(outcome)
        if self.condition == "current" or self.w.protocol()["terminal"]:
            return facts
        if self.condition == "prefix":
            if (
                self.progress.first_edit == step
                and self.rt.team_budget.snapshot()["available_tokens"] > 0
            ):
                menu = controller.public_state(self.w, self.rt, {}, "O-DYNAMIC")["candidates"]
                if any(op["operation"] == "ROLE" for c in menu.values() for op in c["operations"]):
                    self.qualified = True
                    return {
                        **facts,
                        "coverage": self.envelope(
                            "first_changed_version; public user entrypoint verification unknown"
                        ),
                    }
            return {}
        reason = None
        response = outcome.get("response") or {}
        result = response.get("result") or {}
        if (
            self.follow
            and step > self.follow["opportunity"]
            and (
                facts.get("work_event")
                or (
                    (outcome.get("decision") or {}).get("action") == "run_tests"
                    and result.get("executed")
                )
            )
        ):
            self.record(
                "OUTCOME_OBSERVED",
                followup=self.follow,
                opportunity=step,
                source_reference=result.get("source_reference"),
                note="New observable event; semantic match and adoption require review.",
            )
            reason = "new_work_or_test_evidence"
            self.follow = None
        activity = self.progress.public(step)
        if (
            activity["opportunities_since_distinct_activity"] >= self.stall_gap
            and ("stall", self.progress.last_progress) not in self.triggered
        ):
            self.triggered.add(("stall", self.progress.last_progress))
            reason = "activity_gap"
        if (
            not response.get("ok")
            and (response.get("error") or {}).get("rejection")
            and "rejection" not in self.triggered
        ):
            self.triggered.add("rejection")
            reason = "action_rejected"
        if facts.get("incident") or facts.get("work_event"):
            reason = reason or "original_event"
        for key, node in list(self.pending.items()):
            if node["state"] == "cleared":
                self.record("LOCAL_TEST_CLEARED", incident=key, receipt=node.get("cleared_by"))
                del self.pending[key]
            elif "incident" not in facts and step % self.stall_gap == 0:
                facts["incident"] = {k: node[k] for k in ("id", "package", "target_kind", "target")}
                facts["incident"]["receipts"] = self.signals.graph.decision_evidence(node)
                reason = "pending_incident"
                break
        if self.follow and step - self.follow["opportunity"] >= self.stall_gap and not reason:
            reason = "requested_evidence_window_elapsed"
            self.record("REEVALUATION_DUE", followup=self.follow, opportunity=step)
            self.follow = None
        if not reason:
            return {}
        self.record("DETECTED", reason=reason, opportunity=step)
        self.record("PENDING", reason=reason, opportunity=step)
        return {**facts, "coverage": self.envelope(reason)}
