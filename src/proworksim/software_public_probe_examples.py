"""Find public usage examples by resolving the selected API's imports in the original repository."""

import ast
from importlib.util import resolve_name
from pathlib import PurePosixPath


def _names(statements, package):
    """Map import bindings at one scope without importing code from the task."""
    names = {}
    for n in statements:
        if isinstance(n, ast.Import):
            for a in n.names:
                k = a.asname or a.name.split(".")[0]
                names[k] = a.name if a.asname else k
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or ""
            if n.level:
                try:
                    mod = resolve_name("." * n.level + mod, package)
                except (ValueError, ImportError):
                    continue
            for a in n.names:
                names[a.asname or a.name] = mod + "." + a.name
    return names


def usage_examples(files, route, limit=2):
    module = route["module"]
    symbol = route["callable"].split(".", 1)[0]
    root = module.split(".")[0]
    option = route.get("option")
    if not option or limit < 1:
        return []
    aliases = {module + "." + symbol}
    parents = module.split(".")[:-1]
    for i in range(len(parents), 0, -1):
        pkg = ".".join(parents[:i])
        init = files.get("/".join(parents[:i]) + "/__init__.py", "")
        try:
            bindings = _names(ast.parse(init).body, pkg)
        except (SyntaxError, ValueError, RecursionError):
            continue
        aliases.update(pkg + "." + name for name, value in bindings.items() if value in aliases)
    result = []
    for path, text in files.items():
        file = PurePosixPath(path)
        if (
            file.suffix != ".py"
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
        pkg = ".".join(file.parts[:-1])
        globals_ = _names(tree.body, pkg)
        for fn in (
            n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ):
            ns = {**globals_, **_names(fn.body, pkg)}
            nodes = list(ast.walk(fn))
            opts = [
                n
                for n in nodes
                if isinstance(n, ast.Constant)
                and type(n.value) is str
                and (n.value == option or n.value.startswith(option + "="))
            ]
            if not opts:
                continue
            for c in nodes:
                if not isinstance(c, ast.Call) or not isinstance(c.func, (ast.Name, ast.Attribute)):
                    continue
                name = ast.unparse(c.func)
                first, dot, tail = name.partition(".")
                if first not in ns or ns[first] + dot + tail not in aliases:
                    continue
                arg = min(opts, key=lambda n: abs(n.lineno - c.lineno))
                result.append((abs(c.lineno - arg.lineno), path, c.lineno, arg.lineno, name))
    seen = set()
    examples = []
    for _, path, line, option_line, name in sorted(result):
        if (path, line) not in seen:
            examples.append(
                dict(path=path, public_call_line=line, option_line=option_line, public_call=name)
            )
            seen.add((path, line))
        if len(examples) == limit:
            break
    return examples
