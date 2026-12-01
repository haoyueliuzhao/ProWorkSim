"""Public requirement bindings and receipt-based progress for the v250 comparison."""

from . import software_osa_coverage as old
from .software_organization_patch_v247 import sha
from .software_organization_intent_v248_8 import apply, snapshot


class Progress(old.Progress):
    def __init__(self):
        super().__init__()
        self.bindings = {}
        self.engineering = set()

    def observe(self, step, event):
        previous = self.last_progress
        super().observe(step, event)
        dec = event.get("decision") or {}
        op = dec.get("action")
        reply = event.get("response") or {}
        r = reply.get("result") or {}
        if not reply.get("ok"):
            return
        if op in old.READS or op in old.WORK:
            self.last_progress = previous
        if op == "record_public_check" and r.get("executed") and r.get("binding_sequence"):
            # Share the existence of a binding only. Private source contents stay local.
            key = (r["requirement_id"], sha(r["source_reference"]), r["test_sequence"])
            if key not in self.bindings:
                self.bindings[key] = r["binding_sequence"]
                self.last_progress = step
        elif op in old.WORK or op == "run_patch_review_tests":
            if op == "run_patch_review_tests" and not (
                r.get("executed") and r.get("command_executed", True)
            ):
                return
            if op == "integrate_patch" and r.get("conflict_count") != 0:
                return
            key = (
                op,
                r.get("patch_id") or r.get("review_patch_id"),
                r.get("files_sha256"),
                r.get("task_revision"),
                r.get("passed"),
                sha(r.get("selection_normalization")),
            )
            if any(key[1:4]) and key not in self.engineering:
                self.engineering.add(key)
                self.last_progress = step


class Observer(old.PairObserver):
    def __init__(self, checkpoint, condition, stall_gap):
        super().__init__(checkpoint, condition, stall_gap)
        self.progress = Progress()
        self.activation = None
        self.products = {}

    def feedback(self, facts, receipt, proposal):
        super().feedback(facts, receipt, proposal)
        if receipt["status"] == "CHANGE":
            turns = [op["member"] for op in receipt["completed"] if op["operation"] == "TURN"]
            self.activation = (receipt["key"], set(turns))

    def track_product(self, outcome):
        actor = outcome.get("worker_id")
        dec = outcome.get("decision") or {}
        op = dec.get("action")
        reply = outcome.get("response") or {}
        if not reply.get("ok"):
            return
        r = reply.get("result") or {}
        step = self.rt.opportunities
        if self.activation and actor in self.activation[1]:
            key = self.activation[0]
            self.record("WORKER_ACTION", decision_key=key, actor=actor, action=op, opportunity=step)
            product = None
            if op == "fix_patch" and r.get("patch_id"):
                product = ("patch", r["patch_id"])
            elif op == "send_message" and r.get("message_sequence"):
                product = ("message", r["message_sequence"])
            elif (
                op in {"run_tests", "run_patch_review_tests"}
                and r.get("executed")
                and r.get("report_id")
            ):
                product = ("report", r["report_id"])
            if product:
                self.products[product] = (key, actor)
                self.record(
                    "ARTIFACT_PRODUCED",
                    decision_key=key,
                    product=product,
                    actor=actor,
                    opportunity=step,
                    source_reference=r.get("source_reference"),
                    files_sha256=r.get("files_sha256"),
                )
        key = None
        if op == "integrate_patch" and r.get("conflict_count") == 0:
            key = ("patch", r.get("patch_id"))
        elif op == "read_work_event":
            key = ("message", r.get("sequence"))
        if key in self.products and self.products[key][1] != actor:
            self.record(
                "ARTIFACT_ADOPTED" if op == "integrate_patch" else "ARTIFACT_READ",
                decision_key=self.products[key][0],
                product=key,
                actor=actor,
                opportunity=step,
                source_reference=r.get("source_reference"),
            )

    def observe(self, outcome, facts):
        if self.condition == "prefix":
            self.prefix_events.append(outcome)
            if self.rt.opportunities == 8 and not self.w.protocol()["terminal"]:
                self.qualified = True
                return {**facts, "coverage": self.envelope("prespecified opportunity 8")}
            return {}
        if self.condition == "fixed":
            return {}
        if self.condition == "coverage":
            self.track_product(outcome)
        return super().observe(outcome, facts)

    def envelope(self, reason):
        view = super().envelope(reason)
        view["public_binding_counts"] = {
            req["id"]: sum(key[0] == req["id"] for key in self.progress.bindings)
            for req in self.task["requirements"]
        }
        return view

    def resume(self, facts):
        if self.condition == "fixed":
            return {}
        return super().resume(facts)


def public_state(w, rt, evidence, arm):
    state = old.public_state(w, rt, evidence, arm)
    coverage = evidence.get("coverage", {})
    quotes = {r["id"]: r["exact_public_quote"] for r in coverage.get("requirement_sources", [])}
    for obligation in state["obligation_graph"].values():
        obligation.pop("evidence_refs", None)
        obligation["expected_product"] = (
            "work-package result linked to a scoped public behavior and version"
        )
        obligation["behavior_checks"] = [
            dict(
                requirement_id=req,
                public_quote=quotes.get(req),
                bound_receipts=coverage.get("public_binding_counts", {}).get(req, 0),
                semantic_coverage="unconfirmed",
            )
            for req in obligation["requirement_refs"]
        ]
    for candidate in state["candidates"].values():
        for op in candidate["operations"]:
            role = op.get("role")
            if role not in old.ROLES:
                continue
            work = state["organization_graph"]["work"][op["task"]]
            candidate["product_contract"] = dict(
                scope=work["scope"],
                producer=candidate["producer"],
                recipient=candidate["consumer"],
                expected=old.ROLES[role],
                candidate_version="identify exact accessible source",
                delivery="addressed evidence with version, input, observation and limits",
                adoption="recipient cites evidence in a decision or integrates the exact patch",
                write_access="A role alone grants no ownership; use a public evidence report if read-only.",
            )
    return state


def wire(state):
    request = old.wire(state)
    request["messages"][0]["content"] += (
        "\nFor KEEP or ABSTAIN choose candidate_id none and omit change_plan. For CHANGE choose an "
        "offered ID and supply change_plan. Use exactly the schema fields. Inspect previous products "
        "before renewing a role. Check that the producer can perform the proposed work. A read-only "
        "peer can report a versioned counterexample; assign ownership before promising edits. "
        "Require a user-visible input, expected behavior and a check capable of falsifying the repair."
    )
    return request
