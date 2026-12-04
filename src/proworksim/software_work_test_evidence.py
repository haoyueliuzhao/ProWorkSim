"""Link a public test receipt to selected source files, executed cases and explicit behavior claims."""

import ast
from collections import Counter

from .software_osa_primary_v256_6 import exact_assertion, literal, paired_public_input
from .software_osa_reference_v255_5 import passages
from .software_public_test_history import root_pytest_nodes, sympy_cases


def latest_test_file_control(tests, tree):
    for r in reversed(tests):
        if r["tree_hash"] == tree and (
            c := (r.get("baseline_comparison") or {}).get("test_file_control")
        ):
            return {
                "test_sequence": r["test_sequence"],
                **{
                    k: c[k]
                    for k in (
                        "status",
                        "paths",
                        "counts",
                        "changed_definitions",
                        "examples",
                        "interpretation",
                    )
                    if k in c
                },
            }
    return None


def django_module(label, files):
    parts = label.split(".")
    if not all(p.isidentifier() for p in parts):
        return None
    if (
        parts[:1] == ["tests"]
        and "tests/tests/__init__.py" not in files
        and "tests/tests.py" not in files
    ):
        parts = parts[1:]
    for length in range(len(parts), 0, -1):
        stem = "tests/" + "/".join(parts[:length])
        for name in (stem + ".py", stem + "/__init__.py"):
            if name in files:
                return name
    return None


def node_outcomes(event, files):
    ex = (event.get("public_execution") or {}).get("execution", {})
    evidence = ex.get("test_evidence")
    if (
        not event.get("executed")
        or ex.get("hidden_evaluator")
        or ex.get("command_executed") is False
    ):
        return {}
    if not evidence or (
        "sessions" not in evidence and not evidence.get("partial") and not evidence.get("error")
    ):
        # Older native receipts sometimes carry named cases directly. The selection wrapper has no node ID.
        return {
            t["test_id"]: "passed" if t["passed"] else "failed"
            for g in event.get("groups", {}).values()
            for t in g.get("tests", [])
            if "::" in t.get("test_id", "")
            and type(t.get("passed")) is bool
            and not t.get("skipped")
            and t.get("outcome", "passed" if t["passed"] else "failed")
            in {"passed", "failed", "pass", "fail"}
        }
    if not evidence or evidence.get("partial") or evidence.get("error"):
        return {}
    roots = [
        s for s in evidence.get("sessions", []) if s.get("root") and not s.get("parent_run_id")
    ]
    if len(roots) != 1 or roots[0].get("partial") or not ex.get("command_executed"):
        return {}
    root = roots[0]
    if root.get("framework") == "pytest":
        nodes = root_pytest_nodes(event)
        # A fixture exception is evidence of an error, never of a passing behavioral assertion.
        counts = Counter((r.get("nodeid"), r.get("phase")) for r in root.get("test_reports", []))
        for r in root.get("test_reports", []):
            node, phase = r.get("nodeid"), r.get("phase")
            if (
                node
                and phase in {"setup", "teardown"}
                and counts[node, phase] == 1
                and r.get("outcome") == "failed"
                and not r.get("wasxfail")
            ):
                nodes[node] = "error"
        return nodes
    if root.get("framework") == "sympy":
        return {
            n: r["outcome"] for n, r in sympy_cases(event).items() if n.partition("::")[0] in files
        }
    if root.get("framework") != "django":
        return {}
    nodes = {}
    seen = Counter()
    for r in root.get("test_reports", []):
        identifier = r.get("nodeid", "")
        if r.get("phase") != "call" or not identifier:
            continue
        seen[identifier] += 1
        if r.get("outcome") in {"passed", "failed", "error"}:
            path = django_module(identifier, files)
            if path:
                nodes[identifier] = (path + "::" + identifier, r["outcome"])
    return dict(v for k, v in nodes.items() if seen[k] == 1)


def baseline_comparisons(tests, target):
    """A check green on both trees provides regression evidence but does not distinguish this fix."""
    baseline = {
        tuple(r.get("test_command") or ()): r
        for r in tests
        if r.get("on_baseline_content")
        and r.get("execution_status") == "PASSED"
        and r.get("test_command")
    }
    comparisons = {}
    for row in tests:
        command = tuple(row.get("test_command") or ())
        old = baseline.get(command)
        if (
            not old
            or row["tree_hash"] != target
            or row["tree_hash"] == old["tree_hash"]
            or row["execution_status"] != "PASSED"
        ):
            continue
        named = bool(row.get("named_outcomes_digest")) and row["named_outcomes_digest"] == old.get(
            "named_outcomes_digest"
        )
        comparisons[command] = dict(
            baseline_test=old["test_sequence"],
            candidate_test=row["test_sequence"],
            selection=row["selection"],
            same_named_results=named,
            interpretation="Both trees pass this selection. Seek a public input that distinguishes the reported behavior.",
        )
    return list(comparisons.values())


def paths_for(event, files, nodes):
    selection = event.get("public_test_selection") or {}
    names = {n.partition("::")[0] for n in nodes}
    names.update(
        t["test_id"].partition("::")[0].removeprefix("./")
        for g in (event.get("groups") or {}).values()
        for t in g.get("tests", ())
        if isinstance(t.get("test_id"), str)
    )
    for target in selection.get("targets", []):
        if selection.get("kind") == "django":
            module = django_module(target, files)
            if module:
                names.add(module)
        else:
            names.add(target.partition("::")[0].removeprefix("./"))
    return sorted(names.intersection(files))


def quoted_assertion(quote, public_input, expected):
    """Only an explicit literal equality in public task text supplies an independent expectation."""
    wanted = literal(expected)
    try:
        expr = ast.dump(ast.parse(public_input.strip(), mode="eval").body)
    except (SyntaxError, ValueError, RecursionError):
        return False
    for line in quote.splitlines():
        line = line.strip().strip(chr(96)).removeprefix(">>> ").strip()
        if not line.startswith("assert "):
            continue
        try:
            statement = ast.parse(line).body
        except (SyntaxError, ValueError, RecursionError):
            continue
        if len(statement) != 1 or not isinstance(statement[0], ast.Assert):
            continue
        comp = statement[0].test
        if (
            isinstance(comp, ast.Compare)
            and len(comp.ops) == 1
            and isinstance(comp.ops[0], ast.Eq)
            and ast.dump(comp.left) == expr
            and wanted is not None
            and literal(ast.unparse(comp.comparators[0])) == wanted
        ):
            return True
    return False


def matches_check(source, node, public_input, desired):
    if exact_assertion(source, node, public_input, desired):
        return True
    # Django reports dotted TestCase IDs; pytest class members use Class::method.
    parts = node.replace("::", ".").split(".")
    if len(parts) < 2 or desired is None:
        return False
    try:
        tree = ast.parse(source)
        expr = ast.dump(ast.parse(public_input.strip(), mode="eval").body)
    except (SyntaxError, ValueError, RecursionError):
        return False
    methods = [
        m
        for c in tree.body
        if isinstance(c, ast.ClassDef) and c.name == parts[-2] and not c.decorator_list
        for m in c.body
        if isinstance(m, ast.FunctionDef) and m.name == parts[-1] and not m.decorator_list
    ]
    if len(methods) != 1:
        return False
    method = methods[0]
    if not method.body or any(
        not isinstance(s, (ast.Import, ast.ImportFrom)) for s in method.body[:-1]
    ):
        return False
    statement = method.body[-1]
    call = statement.value if isinstance(statement, ast.Expr) else None
    return bool(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "assertEqual"
        and isinstance(call.func.value, ast.Name)
        and len(method.args.args) == 1
        and call.func.value.id == method.args.args[0].arg
        and len(call.args) == 2
        and not call.keywords
        and ast.dump(call.args[0]) == expr
        and literal(ast.unparse(call.args[1])) == desired
    )


def behavior_claim(event, files, claim, requirements, risks):
    rid, value, expected = (claim[k] for k in ("requirement_id", "public_input", "expected_result"))
    basis = "worker_expectation"
    if any(
        r["kind"] == "counterexample"
        and (r["requirement"], r["input"], r["expected"]) == (rid, value, expected)
        for r in risks
    ):
        basis = "frozen_public_counterexample"
    elif quoted_assertion(requirements.get(rid, ""), value, expected):
        basis = "public_issue_assertion"
    else:
        quote = requirements.get(rid, "")
        for key, text in passages({"project_graph": {"issue_source": {"text": quote}}}).items():
            if text.strip() == expected.strip() and paired_public_input(quote, key, value):
                basis = "public_issue_input_and_expected"
                break
    matched = {}
    desired = literal(expected)
    for node, status in node_outcomes(event, files).items():
        path, _, name = node.partition("::")
        if path == claim["check_path"] and matches_check(files[path], name, value, desired):
            matched[node] = status
    outcomes = set(matched.values())
    verified = (
        outcomes == {"passed"} and event.get("passed") is True and basis != "worker_expectation"
    )
    return dict(
        expectation_basis=basis,
        matched_nodes=matched,
        oracle_verified=verified,
        check_status=(
            "matched_check_failed"
            if outcomes - {"passed"}
            else "matched_check_passed"
            if matched
            else "semantic_match_unestablished"
        ),
    )
