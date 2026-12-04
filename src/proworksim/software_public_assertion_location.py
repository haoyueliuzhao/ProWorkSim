"""Attach a source-checked helper assertion to a native public test comparison."""

import ast
from hashlib import sha256
import re


def helper_location(view, raw, files):
    """A traceback locates a failure; the named native reports supply both outcomes."""
    execution = raw.get("execution") or {}
    if execution.get("hidden_evaluator") is not False or view["candidate_tree"] != execution.get(
        "input_tree_sha256"
    ):
        return None
    if view["candidate_source"] != execution.get("source_reference"):
        return None
    cases = [c for c in view["cases"] if c["candidate"]["outcome"] in {"failed", "error"}]
    if len(cases) != 1 or cases[0]["original"]["outcome"] != "passed":
        return None
    case = cases[0]
    node = case["node"]
    path, sep, test = node.partition("::")
    if (
        not sep
        or path not in files
        or path not in (raw["baseline_comparison"].get("test_file_control") or {}).get("paths", [])
    ):
        return None
    output = raw["groups"]["public_repository_tests"]["output"]
    # Multiple failures or a missing traceback are ambiguous, even if one of them matches.
    failed = re.findall(r"^FAILED (\S+)", output, re.M)
    if failed != [node]:
        return None
    frames = re.findall(r"^" + re.escape(path) + r":(\d+): AssertionError\s*$", output, re.M)
    if len(frames) != 1:
        return None
    line = int(frames[0])
    src = files[path]
    try:
        module = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    functions = [
        f for f in ast.walk(module) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    names = test.split("::")[-1].partition("[")[0]
    outer = [f for f in functions if f.name == names]
    inside = [f for f in functions if f.lineno <= line <= f.end_lineno]
    if len(outer) != 1 or not inside:
        return None
    helper = max(inside, key=lambda f: f.lineno)
    if outer[0] is helper or helper.name.startswith("test_"):
        return None
    assertion = next(
        (n for n in ast.walk(helper) if isinstance(n, ast.Assert) and n.lineno == line), None
    )
    marks = re.findall(r"^>\s*(.+?)\s*$", output, re.M)
    if assertion is None or not marks or marks[-1] != src.splitlines()[line - 1].strip():
        return None
    entry = [
        n
        for n in ast.walk(outer[0])
        if isinstance(n, ast.Assert) and src.splitlines()[n.lineno - 1].strip() in marks[:-1]
    ]
    if len(entry) != 1:
        return None
    diagnostics = [s.strip()[:320] for s in re.findall(r"^E\s+(.+)$", output, re.M)][:3]
    return dict(
        node=node,
        source=view["candidate_source"],
        tree=view["candidate_tree"],
        original_outcome="passed",
        candidate_outcome=case["candidate"]["outcome"],
        outer_assertion=ast.get_source_segment(src, entry[0])[:360],
        outer_line=entry[0].lineno,
        helper=helper.name,
        helper_line=line,
        raised_at=ast.get_source_segment(src, assertion)[:360],
        observed=diagnostics,
        source_file_sha256=sha256(src.encode()).hexdigest(),
        native_receipt=view["receipt"],
    )
