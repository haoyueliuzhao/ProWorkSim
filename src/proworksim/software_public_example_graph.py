"""Source-bound example nodes from a public issue. A textual link is not execution evidence."""

import ast
from copy import deepcopy
import doctest
from hashlib import sha256
import re
import textwrap


def expression_nodes(issue):
    """Collect Python fences containing one call expression or assertion plus optional imports, in source order."""
    lines = issue.splitlines()
    nodes = []
    start = None
    fence = ""
    language = ""
    for i, line in enumerate(lines):
        if start is None:
            token = re.fullmatch(r"[ \t]*(`{3,}|~{3,})[ \t]*([\w-]*)[ \t]*", line)
            if token:
                fence, language = token.groups()
                start = i + 1
            continue
        if not re.fullmatch(
            r"[ \t]*" + re.escape(fence[0]) + "{" + str(len(fence)) + ",}[ \t]*", line
        ):
            continue
        body = "\n".join(lines[start:i])
        first = start + 1
        start = None
        if language.lower() not in ("", "py", "python", "python3", "pycon") or len(body) > 16000:
            continue
        code = textwrap.dedent(body).strip()
        try:
            if code.startswith(">>>"):
                examples = doctest.DocTestParser().get_examples(code)
                code = "\n".join(e.source for e in examples)
            tree = ast.parse(code)
        except (SyntaxError, ValueError, RecursionError):
            continue
        statements = [n for n in tree.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
        if len(statements) != 1 or not isinstance(statements[0], (ast.Expr, ast.Assert)):
            continue
        stmt = statements[0]
        expression = stmt.test if isinstance(stmt, ast.Assert) else stmt.value
        if not isinstance(stmt, ast.Assert) and not isinstance(expression, ast.Call):
            continue
        if not any(isinstance(x, ast.Call) for x in ast.walk(expression)):
            continue
        shape = ast.dump(expression, include_attributes=False)
        if any(v["shape"] == shape for v in nodes):
            continue
        nodes.append(
            dict(
                id=f"issue-example-{len(nodes) + 1}",
                lines=[first, i],
                verbatim=body,
                source_sha256=sha256(body.encode()).hexdigest(),
                shape=shape,
            )
        )
    return nodes


def graph(issue_nodes, card, files):
    if len(issue_nodes) < 2 or not any(
        row["candidate"]["outcome"] in {"error", "failed"} for row in card["cases"]
    ):
        return None
    tested = {}
    for row in card["cases"]:
        path, sep, name = row["node"].partition("::")
        if not sep or path not in files:
            continue
        parts = name.partition("[")[0].split("::")
        try:
            body = ast.parse(files[path]).body
        except (SyntaxError, ValueError, RecursionError):
            continue
        fn = None
        for part in parts:
            fn = next(
                (
                    n
                    for n in body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                    and n.name == part
                ),
                None,
            )
            if fn is None:
                break
            body = fn.body
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            tested[row["node"]] = {
                ast.dump(n, include_attributes=False)
                for n in ast.walk(fn)
                if isinstance(n, (ast.Call, ast.Compare))
            }
    examples = []
    for node in issue_nodes[:16]:
        examples.append(
            dict(
                id=node["id"],
                public_issue_lines=node["lines"],
                source_sha256=node["source_sha256"],
                public_excerpt=node["verbatim"][:320],
                excerpt_truncated=len(node["verbatim"]) > 320,
                exact_expression_in_reported_test_source=[
                    n for n, shapes in tested.items() if node["shape"] in shapes
                ],
            )
        )
    return dict(
        source="original public issue",
        total_examples=len(issue_nodes),
        shown=examples,
        candidate=card["candidate_source"],
        executed_test_receipt=card["receipt"],
        relation="Links indicate the exact syntax in a reported test function. Missing links and passing suites alone do not settle these behaviors.",
        next_step="Select an example whose expected public behavior you can justify. Give it its own small named test and run it on the relevant version. A failure in an unrelated example should not prevent this check from executing. Read the issue for the full requirements. Choose the input, expected value and allowed actions yourself.",
    )


def extend(message, issue_nodes, card, files):
    extra = graph(issue_nodes, card, files)
    if extra is None:
        return message
    out = deepcopy(message)
    out["public_issue_examples"] = extra
    return out
