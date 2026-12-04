"""A bounded test-authoring turn for the current responsible worker, using existing native tools."""

import ast
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import PurePosixPath

from . import software_work_scope as scope
from .software_context_builder_v230 import compact, identity
from .tool_outcomes import ToolRejection

NAMES = ("test_public_reported_input", "test_public_working_control")


def _sha(text):
    return sha256(text.encode()).hexdigest()


def _current_examples(src, nodes):
    """Limit the source to the named checks, directly called helpers, and their public setup."""
    try:
        tree = ast.parse(src)
    except (ValueError, SyntaxError, RecursionError):
        return {}
    funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    wanted = {n.rsplit("::", 1)[-1].partition("[")[0] for n in nodes}
    for name in tuple(wanted):
        if name in funcs:
            wanted.update(
                n.func.id
                for n in ast.walk(funcs[name])
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in funcs
            )
    used = {
        n.id
        for name in wanted
        if name in funcs
        for n in ast.walk(funcs[name])
        if isinstance(n, ast.Name)
    }
    setup = []
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            setup.append(ast.unparse(n)[:240])
        elif isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and (t.id in used or t.id.isupper()) for t in n.targets
        ):
            setup.append(ast.unparse(n)[:400])
    return dict(
        examples={
            k: ast.get_source_segment(src, funcs[k])[:3500] for k in sorted(wanted) if k in funcs
        },
        public_setup=setup[:32],
    )


def _records(world, actor, goal):
    return world.audit_state().get("public_check_focus", {}).get(actor, {}).get(goal, [])


def offer(world, actor, shown):
    goal = getattr(world, "repair_verification_goal", None)
    if not goal or not getattr(world, "public_check_focus_enabled", True):
        return None
    active = world.dynamic()["active_work"].get(actor)
    if (
        not active
        or active not in world._editable_packages(actor)
        or goal["requirement"] not in world.dynamic()["work"][active]["scope"]
    ):
        return None
    own = world.org_current_identity(actor)
    proof = world.repair_verification(actor, own, active)
    if not proof or proof["status"] != "open":
        return None
    history = _records(world, actor, goal["id"])
    if len(history) >= 4 or history and not history[-1]["selected"]:
        return None
    files = world._bundle(actor)[2]["files"]
    tree = proof["tree"]
    if not history:
        data = proof["activity_contrasts"]
        replay = getattr(world, "prior_repair_activity", {})
        if (
            not data
            and replay.get("member") == actor
            and replay.get("tree") == tree
            and replay.get("source") == own["source_reference"]
        ):
            data = replay["activity"]
        if not data:
            return None
        target = data[0]["target_node"]
        positive = data[0]["working_node"]
        original = target.partition("::")[0]
        if original not in files or not original.endswith(".py"):
            return None
        dest = str(PurePosixPath(original).with_name("test_repair_" + goal["id"][:12] + ".py"))
        if dest in files:
            return None
        shared = dict(
            original=original, target_node=target, normal_node=positive, path=dest, basis=data[:4]
        )
        stage = "create_file"
    else:
        last = history[-1]
        shared = last["case"]
        dest = shared["path"]
        if dest not in files or _sha(files[dest]) != last["file_sha256"]:
            return None
        if last["stage"] in {"create_file", "write_file"}:
            stage = "run_tests"
        elif last["stage"] == "run_tests" and len(history) == 2:
            selection = dict(kind="pytest", targets=[dest], keyword=" or ".join(NAMES))
            tests = list(world.audit_state()["tests"].values())
            if not any(
                r["worker_id"] == actor
                and r["tree_hash"] == tree
                and r.get("selection") == selection
                and r["test_sequence"] > last["last_test_sequence"]
                for r in tests
            ):
                return None
            stage = "write_file"
        else:
            return None
    lookup = {t["function"]["name"]: t for t in shown.get("tools", []) if "function" in t}
    if stage not in lookup or "dynamic_status" not in lookup:
        return None
    if stage != "run_tests":
        try:
            scope.check_edit(world, actor, stage, {"path": dest})
        except ToolRejection:
            return None
    selection = dict(kind="pytest", targets=[dest], keyword=" or ".join(NAMES))
    tool = deepcopy(lookup[stage])
    params = tool["function"]["parameters"]
    if stage == "run_tests":
        params["properties"] = {"selection": {"type": "object", "enum": [selection]}}
        params["required"] = ["selection"]
    else:
        params["properties"]["path"] = {"type": "string", "enum": [dest]}
        params["properties"]["text"].update(
            description="Complete executable, standalone Python pytest file, including its own imports and both named test definitions. The path goes in path.",
            minLength=1,
        )
    rows = list(world.audit_state()["tests"].values())
    last_seq = max((r["test_sequence"] for r in rows), default=0)
    material = dict(
        actor=actor,
        source=own["source_reference"],
        current_requirement=goal["quote"],
        entry=proof["public_invocation"],
        setting=proof["observed_parameter"],
        target=goal["target"],
        native_action=stage,
        destination=dest,
        case_names=NAMES,
        selection=selection,
    )
    if stage != "run_tests":
        material.update(
            public_measurements=shared["basis"],
            original_public_examples=proof.get("public_usage_examples", []),
            prior_selected_test_module=shared["original"],
            prior_selected_checks=_current_examples(
                files.get(shared["original"], ""), [shared["target_node"], shared["normal_node"]]
            ),
        )
        if stage == "write_file":
            material["your_current_test_file"] = files[dest][:16000]
            last = next(
                (
                    r
                    for r in reversed(rows)
                    if r["worker_id"] == actor
                    and r["tree_hash"] == tree
                    and r.get("selection") == selection
                ),
                {},
            )
            material["last_public_result"] = dict(
                status=last.get("execution_status"),
                errors=last.get("named_failures", [])[:3],
                observed=((last.get("baseline_comparison") or {}).get("test_file_control") or {})
                .get("repair_verification", {})
                .get("cases", [])[:4],
            )
        instruction = (
            "You are the scheduled coding team member. Use this turn to write one standalone public regression test file "
            "for your own existing work. Use the normal public entry, configure the actual issue input and a working control, and use the same measurement in both tests. "
            "The public measurements identify operations with observed differences at the reported input. Choose a relevant operation, observe whether it actually runs "
            "(delegate to its real implementation), and assert that observation in the two named test bodies. Absence of a message alone already passed on both products. "
            "Return the whole Python file as text; include imports and resolve the repository fixture paths from the new file's location. "
            "You may decline with dynamic_status and continue the normal workflow."
        )
    else:
        instruction = (
            "You are the same scheduled coding team member. Your test file exists on the version shown. Run its two named public checks using the provided "
            "selection. The original-product comparison is automatic. You may decline with dynamic_status."
        )
    wire = {
        **shown,
        "messages": [
            dict(role="system", content=instruction),
            dict(role="user", content=compact(material)),
        ],
        "tools": [tool, deepcopy(lookup["dynamic_status"])],
        "tool_choice": "auto",
    }
    marker = dict(
        actor=actor,
        goal=goal["id"],
        stage=stage,
        tree=tree,
        case=shared,
        selection=selection,
        file_sha256=_sha(files[dest]) if dest in files else None,
        last_test_sequence=last_seq,
    )
    return wire, marker


def record(world, marker, response, request_id):
    """Count only a real returned member request. The SDK still validates and applies all tool arguments."""
    calls = response["choices"][0]["message"].get("tool_calls") or []
    stage = marker["stage"]
    chosen = False
    file_sha = marker["file_sha256"]
    if len(calls) == 1 and calls[0]["function"]["name"] == stage:
        try:
            args = json.loads(calls[0]["function"]["arguments"])
            if stage == "run_tests":
                chosen = args.get("selection") == marker["selection"]
            elif args.get("path") == marker["case"]["path"] and isinstance(args.get("text"), str):
                chosen = True
                file_sha = _sha(args["text"])
        except (TypeError, ValueError, AttributeError):
            pass
    if chosen and stage != "run_tests":
        try:
            module = ast.parse(args["text"])
            functions = [
                n.name
                for n in module.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            chosen = all(functions.count(n) == 1 for n in NAMES)
        except (SyntaxError, ValueError, RecursionError):
            chosen = False
    declined = (
        marker.get("allow_status_decline", True)
        and len(calls) == 1
        and calls[0]["function"]["name"] == "dynamic_status"
    )
    with world.store.lock():
        world.state = world.store.load()
        if (
            world._tree_hash(marker["actor"], world.org_current_identity(marker["actor"]))
            != marker["tree"]
        ):
            chosen = False
        rows = (
            world.audit_state()
            .setdefault("public_check_focus", {})
            .setdefault(marker["actor"], {})
            .setdefault(marker["goal"], [])
        )
        if not any(r["request"] == request_id for r in rows):
            rows.append(
                dict(
                    **{**marker, "file_sha256": file_sha},
                    selected=chosen,
                    request=request_id,
                    raw_message=identity(response["choices"][0]["message"]),
                )
            )
            world.store.save(world.state)
    if not calls or chosen or declined:
        return response
    limited = deepcopy(response)
    message = limited["choices"][0]["message"]
    message.pop("tool_calls", None)
    message["content"] = (
        "The verification edit or selection did not bind to the published path, two case names and current version. No tool was executed; ordinary tools resume next turn."
    )
    limited["choices"][0]["finish_reason"] = "stop"
    return limited
