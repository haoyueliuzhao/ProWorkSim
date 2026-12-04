"""Exact, publicly executed pytest node outcomes suitable for comparing two workspace versions."""

from collections import defaultdict
from hashlib import sha256
import json
import re


def sympy_cases(event):
    """Use named native callbacks, or unambiguous error sections in an older complete root receipt."""
    public = event.get("public_execution") or {}
    ex = public.get("execution") or {}
    evidence = ex.get("test_evidence") or {}
    sessions = evidence.get("sessions", [])
    if (
        not event.get("executed")
        or not ex.get("command_executed")
        or ex.get("hidden_evaluator")
        or ex.get("timed_out")
        or evidence.get("partial")
        or evidence.get("error")
        or len(sessions) != 1
    ):
        return {}
    root = sessions[0]
    if (
        root.get("framework") != "sympy"
        or not root.get("root")
        or root.get("parent_run_id")
        or root.get("partial")
    ):
        return {}
    observed = defaultdict(list)
    rows = root.get("test_reports") or []
    if rows:
        digest = root.get("test_reports_sha256")
        if (
            digest
            and sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            != digest
        ):
            return {}
        for r in rows:
            node = r.get("nodeid", "")
            if r.get("phase") == "call" and re.fullmatch(r"[\w./-]+\.py::\w+", node):
                observed[node].append(r)
        return {
            n: rs[0]
            for n, rs in observed.items()
            if len(rs) == 1 and rs[0].get("outcome") in {"passed", "failed", "error"}
        }
    output = (public.get("groups", {}).get("public_repository_tests") or {}).get("output")
    if not isinstance(output, str) or sha256(output.encode()).hexdigest() != ex.get(
        "stdout_sha256"
    ):
        return {}
    blocks = re.split(r"^_{3,} ([\w./-]+\.py):(\w+) _{3,}[ \t]*$", output, flags=re.M)[1:]
    for path, name, block in zip(blocks[::3], blocks[1::3], blocks[2::3], strict=True):
        errors = re.findall(r"^([\w.]+(?:Error|Exception|Warning))(:[^\n]*)?$", block, re.M)
        if len(errors) != 1:
            return {}
        exc, detail = errors[0]
        frames = re.findall(r'^  File "/testbed/([^"]+)", line (\d+), in ([^\n]+)$', block, re.M)
        site = frames[-1] if frames else None
        msg = exc + (detail or ": ")
        observed[path + "::" + name].append(
            dict(
                outcome="failed" if exc == "AssertionError" else "error",
                exception=exc,
                detail=msg[:300],
                project_site=f"{site[0]}:{site[1]}" if site else None,
                signature=sha256(
                    json.dumps(
                        [
                            re.sub(r"0x[\da-fA-F]+", "<address>", msg),
                            (site[0], site[2]) if site else None,
                        ]
                    ).encode()
                ).hexdigest(),
            )
        )
    counts = root.get("counts") or {}
    if len(observed) != counts.get("failed", 0) + counts.get("errors", 0) or any(
        len(rs) != 1 for rs in observed.values()
    ):
        return {}
    return {n: rs[0] for n, rs in observed.items()}


def failure_details(event, nodes):
    """Attach a diagnostic only when a complete public traceback uniquely names a journal failure."""
    public = event.get("public_execution") or {}
    execution = public.get("execution") or {}
    evidence = execution.get("test_evidence") or {}
    sessions = evidence.get("sessions") or []
    if len(sessions) == 1 and sessions[0].get("framework") == "sympy":
        return {
            node: dict(
                phase="call",
                assertion_observed=r["exception"] == "AssertionError",
                **{k: r.get(k) for k in ("exception", "signature", "detail", "project_site")},
            )
            for node, r in sympy_cases(event).items()
            if node in nodes and r.get("signature") and r.get("exception")
        }
    if (
        execution.get("hidden_evaluator")
        or len(sessions) != 1
        or evidence.get("partial")
        or evidence.get("error")
        or sessions[0].get("framework") != "pytest"
    ):
        return {}
    failed = defaultdict(list)
    for node, outcome in nodes.items():
        if outcome in {"failed", "error"}:
            failed[node.partition("::")[2].replace("::", ".")].append(node)
    if not failed:
        return {}
    output = ((public.get("groups") or {}).get("public_repository_tests") or {}).get("output")
    if not isinstance(output, str) or sha256(output.encode()).hexdigest() != execution.get(
        "stdout_sha256"
    ):
        return {}
    observed = defaultdict(list)
    for title, block in re.findall(
        r"^_{3,} ([^\n]+?) _{3,}\n([\s\S]*?)(?=^_{3,} |^={3,} |\Z)", output, re.M
    ):
        phase = "call"
        match = re.fullmatch(r"ERROR at (setup|teardown) of (.+)", title)
        if match:
            phase, title = match.groups()
        if len(failed.get(title, ())) != 1:
            continue
        error = next(
            (
                line[1:].strip()
                for line in block.splitlines()
                if line.startswith("E ") and line[1:].strip()
            ),
            "",
        )
        if not error:
            continue
        exc = re.match(r"([\w.]+(?:Error|Exception|Failure))\b", error)
        assertion = error.startswith(("assert ", "AssertionError"))
        frames = re.findall(r"^([\w./-]+\.py):(\d+):(?: in ([^\n]+))?", block, re.M)
        local = [
            (path, line, fn)
            for path, line, fn in frames
            if not path.startswith("/") and "site-packages/" not in path
        ]
        project = [f for f in local if not (f[0].startswith("tests/") or "/tests/" in f[0])]
        frame = (project or local or [None])[-1]
        observed[failed[title][0]].append(
            dict(
                phase=phase,
                exception="AssertionError" if assertion else exc[1] if exc else "unclassified",
                assertion_observed=assertion,
                detail=error[:300],
                project_site=(f"{frame[0]}:{frame[1]}" if frame else None),
                signature=sha256(re.sub(r"0x[\da-fA-F]+", "<address>", error).encode()).hexdigest(),
            )
        )
    return {node: rows[0] for node, rows in observed.items() if len(rows) == 1}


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
        nodes = root_pytest_nodes(e)
        outcome = nodes.get(target)
        if outcome not in {"passed", "failed"}:
            return None
        evidence = e["public_execution"]["execution"]["test_evidence"]
        pair[command] = dict(
            sequence=e["sequence"],
            version=e["source_reference"],
            node_outcome=outcome,
            selection=e.get("public_test_selection"),
            journal_evidence_sha256=evidence.get("evidence_sha256"),
            failure_observation=failure_details(e, nodes).get(target)
            if outcome == "failed"
            else None,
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
    observed = [r["failure_observation"] for r in (a, b)]
    relation = "unknown"
    if all(observed):
        relation = (
            "same_observed_error"
            if observed[0]["signature"] == observed[1]["signature"]
            else "different_observed_errors"
        )
    return dict(
        member=actor,
        public_pytest_node=target,
        earlier=a,
        later=b,
        error_comparison=relation,
        same_recorded_selection=a["selection"] == b["selection"]
        if a["selection"] and b["selection"]
        else None,
        basis="Both complete root pytest journals report the actual call for this named node, with successful setup and teardown.",
        attribution="The paired receipts establish observed outcomes. The causal effect of the code change remains undetermined.",
    )
