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
