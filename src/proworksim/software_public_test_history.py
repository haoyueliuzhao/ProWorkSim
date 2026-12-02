"""Exact, publicly executed pytest node outcomes suitable for comparing two workspace versions."""

from collections import defaultdict


def root_pytest_nodes(event):
    if (
        event.get("kind") != "test"
        or not event.get("executed")
        or not event.get("source_reference")
    ):
        return {}
    execution = (event.get("public_execution") or {}).get("execution") or {}
    evidence = execution.get("test_evidence") or {}
    if (
        not execution.get("command_executed")
        or execution.get("hidden_evaluator")
        or evidence.get("partial")
        or evidence.get("error")
    ):
        return {}
    roots = [
        s for s in evidence.get("sessions", []) if s.get("root") and not s.get("parent_run_id")
    ]
    if len(roots) != 1:
        return {}
    session = roots[0]
    if session.get("framework") != "pytest" or session.get("partial"):
        return {}
    phases = defaultdict(list)
    for report in session.get("test_reports", []):
        node = report.get("nodeid")
        if node and not report.get("wasxfail"):
            phases[node].append((report.get("phase"), report.get("outcome")))
    nodes = {}
    for node, reports in phases.items():
        # A skipped call, repeated parametrization identity, or fixture error cannot attest this comparison.
        if len(reports) != 3:
            continue
        results = dict(reports)
        if results.get("setup") == results.get("teardown") == "passed" and results.get("call") in (
            "passed",
            "failed",
        ):
            nodes[node] = results["call"]
    return nodes


def named_outcome_comparison(events, trigger):
    """Attach two actual executions of one public node, with the differing run context visible."""
    if trigger.get("type") not in {"regression", "failure"} or not isinstance(
        trigger.get("target"), str
    ):
        return None
    previous = trigger.get("previous") or {}
    before, after = previous.get("command"), trigger.get("command")
    actor = trigger.get("member")
    target = trigger["target"]
    if not before or not after or before == after or not actor:
        return None
    pair = {}
    for e in events:
        if (
            e.get("kind") != "test"
            or e.get("actor_id") != actor
            or e.get("operation_id") not in (before, after)
        ):
            continue
        command = e["operation_id"]
        if command in pair:
            return None
        outcome = root_pytest_nodes(e).get(target)
        if outcome not in {"passed", "failed"}:
            return None
        evidence = e["public_execution"]["execution"]["test_evidence"]
        pair[command] = dict(
            sequence=e["sequence"],
            version=e["source_reference"],
            node_outcome=outcome,
            selection=e.get("public_test_selection"),
            journal_evidence_sha256=evidence.get("evidence_sha256"),
        )
    if set(pair) != {before, after}:
        return None
    a, b = pair[before], pair[after]
    if (
        a["sequence"] >= b["sequence"]
        or a["version"] != previous.get("source")
        or b["version"] != trigger.get("source")
        or a["version"] == b["version"]
        or a["version"]["object_id"] != b["version"]["object_id"]
        or a["node_outcome"] != ("passed" if trigger["type"] == "regression" else "failed")
        or b["node_outcome"] != "failed"
    ):
        return None
    return dict(
        member=actor,
        public_pytest_node=target,
        earlier=a,
        later=b,
        same_recorded_selection=a["selection"] == b["selection"]
        if a["selection"] and b["selection"]
        else None,
        basis="Both complete root pytest journals report the actual call for this named node, with successful setup and teardown.",
        attribution="The paired receipts establish observed outcomes. The causal effect of the code change remains undetermined.",
    )
