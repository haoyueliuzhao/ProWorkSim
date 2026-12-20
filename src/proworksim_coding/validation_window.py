"""Factorial B8 validation. Separate member reports, automatic observations and OSA."""

from copy import deepcopy
import json

from .coordination_window import Window
from .windows import wire, parse, selection


class ValidationWindow(Window):
    def __init__(self, automatic, dynamic):
        super().__init__()
        self.automatic = automatic
        self.dynamic = dynamic
        self.assessed = set()

    def visible(self, t):
        if not self.automatic:
            return {}
        lead = t.plan["integrator"]
        tree = t.current[lead]
        summaries = {}
        for m, records in t.checks.items():
            if m == lead:
                continue
            received = [
                x["seen"]
                for x in t.messages.values()
                if x["author"] == lead
                and x["recipient"] == m
                and x["seen"]
                and x["patch"]
                and x["tree"] == tree
            ]
            if not received:
                continue
            latest = {}
            for r in records:
                if r["tree"] != tree or r["event"] <= min(received) or r["runner"] == "probe":
                    continue
                latest[r["invocation"], r["status"]] = r
            if latest:
                summaries[m] = list(latest.values())[-6:]
        return summaries

    def context(self, t, m, left):
        ctx = super().context(t, m, left)
        if m == t.plan["integrator"]:
            # Preserve own checks in every arm. No peer evidence without a
            # selected automatic route or a message sent by its producer.
            ctx["candidate_checks"] = {a: v for a, v in ctx["candidate_checks"].items() if a == m}
            ctx["automatic_peer_checks"] = self.visible(t)
            ctx["interpretation"] = (
                "Automatic observations are execution facts only. Resolve a regression on the current version before repeating a request. A missing label, setup error, timeout or empty suite leaves behavior unknown. A baseline pass followed by a candidate failure indicates regression risk."
            )
        if m != t.plan["integrator"]:
            ctx["reporting"] = (
                "Report the actual result or inability to test to the integrator via share. A tool observation alone does not communicate your assessment."
            )
        return ctx

    def assess(self, t, model):
        if not self.dynamic or len(t.package) < 2 or self.state == "TRANSITIONING" or t.queue:
            return
        lead = t.plan["integrator"]
        tree = t.current[lead]
        signals = self.visible(t)
        changes = {(m, x["status"], x.get("target")) for m, rows in signals.items() for x in rows}
        changes.update(
            (lead, r["status"], r.get("target"))
            for r in t.checks.get(lead, [])
            if r["tree"] == tree and r["runner"] != "probe"
        )
        incoming = tuple(f for f, x in t.messages.items() if x["recipient"] == lead and x["seen"])
        key = (tree, frozenset(changes), incoming)
        if key in self.assessed or model.remaining < t.turnaround(list(t.package) + [lead]) + 16384:
            return
        self.assessed.add(key)
        # Compare the same decision space, with only the information available to the lead.
        view = deepcopy(t)
        for a in list(view.checks):
            if a != lead:
                view.checks[a] = signals.get(a, [])
                if a in view.package and view.work[view.package[a]]["status"] in (
                    "verified",
                    "check_failed",
                ):
                    view.work[view.package[a]]["status"] = "started"
        request = wire(view, model.remaining, "T2")
        facts = json.loads(request["messages"][1]["content"])
        facts["history"]["checked_versions"] = (
            [tree]
            if any(x["status"] == "passed" for x in view.checks[lead] if x["tree"] == tree)
            and not any(
                x["status"] == "failed"
                for rows in view.checks.values()
                for x in rows
                if x["tree"] == tree
            )
            else []
        )
        request["messages"][0]["content"] += (
            " Distinguish failed behavior from blocked verification (invalid_target, no_cases, timeout, runner_error, unconfirmed). Compare the reference and candidate when available. Avoid redundant assignments. A reviewer may still need to explain a result. Choose only an available operation."
        )
        request["messages"][1]["content"] = json.dumps(facts, ensure_ascii=False)
        response = model("OSA", request)
        if response.get("stop"):
            return
        try:
            choice = parse(response, request)
        except (ValueError, KeyError, TypeError, AttributeError):
            choice = dict(action="INVALID", operation=None)
        op = choice["operation"]
        if op not in selection(t, model.remaining):
            op = None
        t.emit(
            "assessment",
            "OSA",
            lead,
            request=response["id"],
            decision=choice,
            operation=op,
            tokens=response["usage"]["total_tokens"],
            shared_checks=[x["event"] for rows in signals.values() for x in rows],
        )
        if not op:
            return
        self.scope = None
        self.target = None
        self.present = {}
        self.new_evidence = []
        self.start(t, op, model.remaining)
