"""Choose a device from evidence on the selected public test rather than from its repository."""

import ast
from pathlib import PurePosixPath


def _name(expr):
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return _name(expr.value) + "." + expr.attr
    return ""


def _explicit(decorator):
    node = decorator.func if isinstance(decorator, ast.Call) else decorator
    name = _name(node)
    if name in {
        "require_torch_gpu",
        "testing_utils.require_torch_gpu",
        "transformers.testing_utils.require_torch_gpu",
        "pytest.mark.cuda",
        "pytest.mark.requires_cuda",
    }:
        return name
    if name == "pytest.mark.skipif" and isinstance(decorator, ast.Call) and decorator.args:
        cond = decorator.args[0]
        if (
            isinstance(cond, ast.UnaryOp)
            and isinstance(cond.op, ast.Not)
            and isinstance(cond.operand, ast.Call)
            and _name(cond.operand.func) == "torch.cuda.is_available"
        ):
            return "skipif(not torch.cuda.is_available())"
    return None


def device_for_selection(selection, files):
    targets = selection.get("targets") or []
    if selection.get("kind") != "pytest" or not targets:
        return {
            "device": "cpu",
            "reason": "full or unspecified selection; no blanket GPU allocation",
        }
    evidence = []
    for target in targets:
        path, *names = target.split("::")
        if not names or PurePosixPath(path).suffix != ".py" or path not in files:
            return {"device": "cpu", "reason": "file-level, mixed or unbound selection"}
        try:
            body = ast.parse(files[path]).body
        except (SyntaxError, ValueError):
            return {"device": "cpu", "reason": "unresolved public source"}
        markers = []
        for name in names:
            wanted = name.split("[", 1)[0]
            node = next(
                (
                    n
                    for n in body
                    if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name == wanted
                ),
                None,
            )
            if node is None:
                return {"device": "cpu", "reason": "selected node is not source-bound"}
            markers.extend(m for d in node.decorator_list if (m := _explicit(d)))
            body = node.body
        if not markers:
            return {
                "device": "cpu",
                "reason": "no unconditional CUDA requirement on all selected nodes",
            }
        evidence.append(dict(target=target, marker=markers[0]))
    return {
        "device": "cuda",
        "reason": "every explicitly selected test is CUDA-gated",
        "evidence": evidence,
    }
