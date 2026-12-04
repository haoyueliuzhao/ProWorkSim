"""Locate public, pre-existing usage examples for a declared entry point without inspecting outcomes."""

import ast
from pathlib import PurePosixPath


def usage_examples(files, route, limit=2):
    module = route["module"]
    symbol = route["callable"].split(".", 1)[0]
    option = route.get("option")
    root = module.split(".", 1)[0]
    if not option:
        return []
    found = []
    for path, text in files.items():
        file = PurePosixPath(path)
        if (
            not path.endswith(".py")
            or not ("tests" in file.parts or file.name.startswith("test_"))
            or not isinstance(text, str)
            or option not in text
            or root not in text
            or len(text) > 650000
        ):
            continue
        try:
            tree = ast.parse(text)
        except (ValueError, SyntaxError, RecursionError):
            continue
        imports = set()
        for n in ast.walk(tree):
            if (
                isinstance(n, ast.ImportFrom)
                and n.module
                and (n.module == root or n.module.startswith(root + "."))
            ):
                imports.update(a.asname or a.name for a in n.names if a.name == symbol)
            elif isinstance(n, ast.Import):
                imports.update(
                    a.asname or root
                    for a in n.names
                    if a.name == root or a.name.startswith(root + ".")
                )
        if not imports:
            continue
        for fn in (
            n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ):
            literals = [
                n
                for n in ast.walk(fn)
                if isinstance(n, ast.Constant)
                and type(n.value) is str
                and (n.value == option or n.value.startswith(option + "="))
            ]
            if not literals:
                continue
            calls = []
            for n in ast.walk(fn):
                if not isinstance(n, ast.Call):
                    continue
                name = ast.unparse(n.func)
                if (
                    name in imports
                    and isinstance(n.func, ast.Name)
                    or (name.rsplit(".", 1)[-1] == symbol and name.split(".", 1)[0] in imports)
                ):
                    calls.append(n)
            for c in calls:
                arg = min(literals, key=lambda n: abs(n.lineno - c.lineno))
                found.append(
                    (
                        abs(c.lineno - arg.lineno),
                        path,
                        c.lineno,
                        dict(
                            path=path,
                            public_call_line=c.lineno,
                            option_line=arg.lineno,
                            public_call=ast.unparse(c.func),
                        ),
                    )
                )
    result = []
    used = set()
    for _, path, line, record in sorted(found, key=lambda r: r[:3]):
        if (path, line) not in used:
            result.append(record)
            used.add((path, line))
        if len(result) >= limit:
            break
    return result
