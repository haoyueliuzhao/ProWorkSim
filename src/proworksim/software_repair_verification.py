"""Source-bound evidence that an original defect is reproduced and changes on a candidate."""

import ast
from collections import defaultdict
from hashlib import sha256
import json
import re


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def objective(row):
    """A strict repair witness is an explicit, public task obligation; ordinary tasks may use green regression checks."""
    goal = row.get("repair_verification")
    if goal is None:
        return None
    quotes = {r["id"]: r["exact_public_quote"] for r in row["requirements"]}
    text = quotes.get(goal["requirement"], "")
    route = goal["route"]
    source = route.get("ini")
    public_terms = [str(goal["target"])]
    if source:
        public_terms.extend([route["option"].lstrip("-"), source["key"]])
    elif route.get("option"):
        public_terms.append(route["option"].lstrip("-"))
    if not goal["public_entry"] or not any(
        goal["public_entry"].casefold() in q.casefold() for q in quotes.values()
    ):
        raise ValueError("The named public entry is absent from the task")
    if not text or not all(term and term.casefold() in text.casefold() for term in public_terms):
        raise ValueError("Repair objective must cite the original public entry, setting and target")
    if not all(
        isinstance(route.get(k), str) and re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", route[k])
        for k in ("module", "callable", "parameter")
    ):
        raise ValueError("Invalid public API probe")
    if (
        goal["control"] not in {"positive_integer", "different"}
        or source
        and not route.get("option")
    ):
        raise ValueError("Invalid contrast input definition")
    return {**goal, "quote": text, "id": digest(goal)}


def observed_inputs(reply):
    """Read only unique, complete call-phase observations from the root public process."""
    ex = reply["execution"]
    ev = ex.get("test_evidence") or {}
    roots = [s for s in ev.get("sessions", []) if s.get("root") and not s.get("parent_run_id")]
    if (
        ex.get("hidden_evaluator")
        or not ex.get("command_executed")
        or ex.get("timed_out")
        or ev.get("error")
        or ev.get("partial")
        or len(roots) != 1
    ):
        return {}
    root = roots[0]
    reports = root.get("test_reports") or []
    if root.get("partial") or not reports or root.get("test_reports_sha256") != digest(reports):
        return {}
    rows = defaultdict(list)
    for r in reports:
        if r.get("phase") == "call":
            rows[r["nodeid"]].append(r)
    return {
        n: v[0]["repair_inputs"]
        for n, v in rows.items()
        if len(v) == 1
        and not v[0].get("wasxfail")
        and v[0].get("outcome") in ("passed", "failed")
        and v[0].get("repair_inputs")
    }


def direct_assertion(node, detail, files, parsed):
    """Exclude fixture/collection failures and a helper assertion that prevented the intended check."""
    if not detail or detail.get("phase") != "call" or detail.get("assertion_observed") is not True:
        return False
    path, _, tail = node.partition("::")
    loc, _, lineno = str(detail.get("project_site") or "").rpartition(":")
    if path != loc or not lineno.isdigit() or path not in files:
        return False
    if path not in parsed:
        try:
            parsed[path] = ast.parse(files[path])
        except (ValueError, SyntaxError, RecursionError):
            parsed[path] = None
    fn = parsed[path]
    for part in tail.partition("[")[0].split("::"):
        fn = next(
            (
                x
                for x in getattr(fn, "body", ())
                if isinstance(x, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and x.name == part
            ),
            None,
        )
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    line = int(lineno)
    return any(isinstance(s, ast.Assert) and s.lineno <= line <= s.end_lineno for s in ast.walk(fn))


def compare(goal, before, after, nodes, files):
    """Bind the same named assertions and actually exercised inputs on both isolated product trees."""
    previous = (
        (before.get("repair_inputs") or {})
        if before.get("source") == "original_code_with_candidate_tests"
        else {}
    )
    observations = observed_inputs(after)
    parsed = {}
    records = []
    for node, now in sorted(nodes.items()):
        then = before["nodes"].get(node)
        a, b = previous.get(node, {}), observations.get(node, {})
        if then not in ("failed", "passed", "error") or now not in ("failed", "passed", "error"):
            continue
        valid = all(r.get("objective") == goal["id"] and r.get("complete") for r in (a, b))
        # A target may also be exercised as setup for a control. Distinct, exclusive cases keep their meanings.
        values = a.get("values", []) if valid and a.get("values") == b.get("values") else []
        status = "unbound_input"
        if len(values) == 1:
            if values[0] == "target":
                if then == "passed" and now == "passed":
                    status = "target_passes_both"
                elif (
                    then == "failed"
                    and now == "passed"
                    and direct_assertion(node, before["errors"].get(node), files, parsed)
                ):
                    status = "target_assertion_changed"
                else:
                    status = "target_not_demonstrated"
            elif values[0].startswith("control:"):
                status = (
                    "positive_control" if then == now == "passed" else "control_not_demonstrated"
                )
        records.append(
            dict(node=node, original=then, candidate=now, evidence=status, values=values)
        )
    return dict(objective=goal["id"], cases=records)


def public_assessment(rows, tree):
    """State what workers' edited checks established even when no strict repair objective was declared."""
    counts = defaultdict(int)
    for r in rows:
        comparison = r.get("baseline_comparison") or {}
        c = comparison.get("test_file_control") or {}
        if (
            r.get("tree_hash") == tree == comparison.get("candidate_tree")
            and comparison.get("selection") == r.get("selection")
            and c.get("status") == "compared"
            and c.get("comparison_id")
            and c.get("reference_tree")
            and comparison.get("baseline_tree")
        ):
            for kind, number in c.get("changed_definitions", {}).items():
                counts[kind] += number
    if not counts:
        return None
    if counts["failure_to_pass"]:
        status = "difference_observed_check_issue_alignment"
    elif all(k == "passes_on_both" or not v for k, v in counts.items()):
        status = "regression_only"
    else:
        status = "unresolved_comparison"
    return dict(tree=tree, status=status, observed_counts={k: v for k, v in counts.items() if v})


def public_summary(proof):
    return {
        k: v
        for k, v in proof.items()
        if k not in ("target_witnesses", "positive_controls", "test_sequences")
    } | {
        "target_cases": len(proof["target_witnesses"]),
        "control_cases": len(proof["positive_controls"]),
    }


def assess(rows, tree, goal, baseline_tree):
    """Never inherit a witness from a different tree. Conflicting repeats cannot establish the claim."""
    observations = defaultdict(set)
    tests = set()
    paired_count = both_green = 0
    for r in rows:
        comparison = r.get("baseline_comparison") or {}
        if (
            r.get("tree_hash") != tree
            or comparison.get("candidate_tree") != tree
            or comparison.get("baseline_tree") != baseline_tree
            or comparison.get("selection") != r.get("selection")
        ):
            continue
        control = comparison.get("test_file_control") or {}
        if (
            control.get("status") != "compared"
            or not control.get("reference_tree")
            or not control.get("comparison_id")
        ):
            continue
        paired_count += 1
        both_green += control.get("changed_definitions", {}).get("passes_on_both", 0)
        witness = control.get("repair_verification") or {}
        if witness.get("objective") != goal["id"]:
            continue
        for case in witness["cases"]:
            observations[case["node"]].add(case["evidence"])
        tests.add(r["test_sequence"])
    targets = sorted(
        n for n, items in observations.items() if items == {"target_assertion_changed"}
    )
    positive = sorted(n for n, items in observations.items() if items == {"positive_control"})
    if targets and positive:
        guidance = "The declared public comparison and working control are present on this tree. Continue its applicable delivery steps."
    elif targets:
        guidance = "The target distinguished the two products. Run a separate working-input case at the same public entry, with the same current candidate."
    else:
        guidance = (
            "The target still needs a failing original and passing candidate assertion at the reported public entry. "
            "If output is quiet on both, observe whether the disabled operation actually ran. Keep an independent positive case on the same tree."
        )
    return dict(
        requirement=goal["requirement"],
        objective=goal["id"],
        tree=tree,
        status="demonstrated" if targets and positive else "open",
        target_witnesses=targets[:4],
        positive_controls=positive[:4],
        paired_runs=paired_count,
        unchanged_passes=both_green,
        test_sequences=sorted(tests),
        observed=sorted(set().union(*observations.values())) if observations else [],
        public_obligation=goal["quote"][:720],
        entry=goal["public_entry"],
        observed_parameter=goal["route"].get("ini", {}).get("key", goal["route"]["parameter"]),
        target_value=goal["target"],
        next_check=guidance,
    )
