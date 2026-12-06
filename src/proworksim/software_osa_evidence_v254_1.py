"""Prospective revision. Frozen v254 policies and raw receipts stay reproducible."""

import json
from . import software_osa_evidence_v253 as previous
from .software_report_use_v254_1 import ReportUse

old = previous.old
snapshot = previous.snapshot
apply = previous.apply


def correct_roles(state):
    for candidate in state["candidates"].values():
        contract = candidate.get("role_product")
        if not contract or contract["role"] != "verify":
            continue
        op = next(o for o in candidate["operations"] if o["operation"] == "VERIFY")
        task = op["task"]
        package = state["organization_graph"]["work"][task]
        contract.update(
            producer=op["member"],
            recipient=package["owner"],
            work_package=task,
            requirements=package.get("requirement_refs", package["scope"]),
        )


def public_state(world, runtime, evidence, arm):
    state = previous.public_state(world, runtime, evidence, arm)
    correct_roles(state)
    review = state["project_graph"]["work_review"]
    # Only identity, version and receipt counts cross the strategy boundary.
    review["matched_reports"] = [
        dict(
            sequence=m["sequence"],
            producer=m["producer"],
            recipient=m["recipient"],
            source=m["claims"][0]["source"],
            requirements=sorted({c["requirement"] for c in m["claims"]}),
            delivered=bool(m["claims"]),
            read=bool(m["reads"]),
            referenced=bool(m["uses"]),
            accepted_on_same_version=bool(m["same_version_accepted"]),
            requirement_satisfied="unknown",
        )
        for m in list(world.contract_observer.report_use.messages.values())[-10:]
    ]
    return state


def wire(state):
    request = previous.wire(state)
    request["messages"][0]["content"] += (
        "\nWhen the issue supplies an example with an expected outcome, compare that outcome with what "
        "the team's checks actually assert. A passing review confirms the assertion it exercised. "
        "If the two expectations may differ, identify the public example and who could check that "
        "difference on the current candidate. A cited report alone cannot settle this question."
    )
    return request


class Observer(previous.Observer):
    def __init__(self, *args):
        super().__init__(*args)
        self.report_use = ReportUse()
        self.activated_at = {}

    def activate(self, receipt, candidate):
        self.activated_at.setdefault(receipt["key"], self.rt.opportunities)
        super().activate(receipt, candidate)

    def track_product(self, event):
        super().track_product(event)
        self.report_use.observe(self.rt.opportunities, event, self.contracts, self.activated_at)
