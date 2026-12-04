"""Compare reached, unchanged product functions inside the same observed public invocation."""

import ast


def edited_modules(original, candidate, root, limit=8):
    names = []
    for path, src in candidate.items():
        if (
            not (path.startswith(root + "/") or path == root + ".py")
            or not path.endswith(".py")
            or original.get(path) == src
        ):
            continue
        parts = path[:-3].split("/")
        if {"tests", "test"}.intersection(parts) or not all(p.isidentifier() for p in parts):
            continue
        names.append(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
    return sorted(set(names))[:limit]


def functions(src):
    try:
        module = ast.parse(src)
    except (ValueError, SyntaxError, RecursionError):
        return {}
    result = {}

    def visit(scope, prefix):
        for n in scope:
            if isinstance(n, ast.ClassDef):
                visit(n.body, prefix + n.name + ".")
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + n.name
                line = min([n.lineno, *[x.lineno for x in n.decorator_list]])
                result[line] = (name, ast.dump(n), n.lineno)
                visit(n.body, name + ".")

    visit(module.body, "")
    return result


def contrasts(goal, original_inputs, candidate_inputs, cases, before_files, after_files):
    """Diagnostics only. Never turn a changed call count into a passing behavioral assertion."""
    targets = [c["node"] for c in cases if c["evidence"] == "target_passes_both"]
    controls = [c["node"] for c in cases if c["evidence"] == "positive_control"]
    if not targets or not controls:
        return []
    shared = {}
    for module in goal.get("activity_modules", ()):
        path = module.replace(".", "/") + ".py"
        if path not in before_files:
            path = module.replace(".", "/") + "/__init__.py"
        if path not in before_files or path not in after_files:
            continue
        old = functions(before_files[path])
        new = functions(after_files[path])
        by_name = {
            name: (line, content, location) for line, (name, content, location) in new.items()
        }
        for previous, (name, content, _) in old.items():
            after = by_name.get(name)
            if after and after[1] == content:
                shared[module + ":" + str(previous)] = (
                    module + ":" + str(after[0]),
                    path,
                    name,
                    after[2],
                )
    results = []
    for t in targets:
        for p in controls:
            rows = [
                original_inputs[t],
                candidate_inputs[t],
                original_inputs[p],
                candidate_inputs[p],
            ]
            if not all(r.get("activity_complete") for r in rows):
                continue
            for first, (second, path, name, line) in shared.items():
                a, b, c, d = [
                    r["activity"].get(k, 0) for r, k in zip(rows, (first, second, first, second))
                ]
                if a == b or min(c, d) < 1:
                    continue
                results.append(
                    dict(
                        path=path,
                        function=name,
                        line=line,
                        target_node=t,
                        working_node=p,
                        target_original=a,
                        target_candidate=b,
                        working_original=c,
                        working_candidate=d,
                    )
                )
    results.sort(
        key=lambda v: (
            v["target_candidate"] != 0 and v["target_original"] != 0,
            v["working_original"] != v["working_candidate"],
            v["function"].split(".")[-1].startswith("_"),
            abs(v["working_original"] - v["target_original"]),
            v["path"],
            v["function"],
            v["target_node"],
            v["working_node"],
        )
    )
    return results[:4]
