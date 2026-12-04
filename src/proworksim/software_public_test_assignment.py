"""Present one unambiguous native action for an already assigned, evidence-backed verification turn."""

import ast
from copy import deepcopy
import json
from pathlib import PurePosixPath


def concrete_view(offer, world, actor):
    if offer is None:
        return None
    wire, marker = offer
    if marker.get("allow_status_decline") is False:
        return offer
    payload = json.loads(wire["messages"][1]["content"])
    payload["assigned_work_package"] = world.dynamic()["active_work"].get(actor)
    if marker["stage"] != "run_tests":
        files = world._bundle(actor)[2]["files"]
        fragments = payload["prior_selected_checks"]
        text = "\n".join(
            [*fragments.get("public_setup", []), *fragments.get("examples", {}).values()]
        )
        try:
            strings = {
                n.value
                for n in ast.walk(ast.parse(text))
                if isinstance(n, ast.Constant)
                and type(n.value) is str
                and len(n.value) < 128
                and PurePosixPath(n.value).suffix in {".py", ".txt", ".json", ".csv"}
            }
        except (ValueError, SyntaxError, RecursionError):
            strings = set()
        fixture_names = {PurePosixPath(v).name for v in strings}
        public_paths = sorted(p for p in files if PurePosixPath(p).name in fixture_names)
        payload["repository_paths_matching_earlier_fixture_names"] = public_paths[:12]
        instruction = (
            "You are the member assigned to write the public regression check now. The task, permission, editable destination and "
            "both function names are supplied below. Send the native file tool a path and the complete executable Python source "
            "of the standalone test module in text. Your job this turn is to produce this file. Use the reported public entry and "
            "actual setting. Pick a relevant operation from the paired observations, count it without changing the real computation, "
            "and check the same quantity with a working input. Both original and candidate already satisfied the earlier quiet-output "
            "assertion. Use real repository fixtures or create suitable independent fixtures in the tests. Keep both behavioral assertions "
            "in their respective named test bodies. If the assignment cannot be carried out, give a short explanation without a tool call."
        )
    else:
        instruction = (
            "You are the same responsible member. Your file exists on the stated source and version. Use the native run_tests tool with the "
            "exact two-case selection supplied below. Both product versions will be run. If this cannot be done, explain briefly without a tool call."
        )
    result = dict(
        wire,
        messages=[
            dict(role="system", content=instruction),
            dict(
                role="user", content=json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            ),
        ],
        tools=[deepcopy(t) for t in wire["tools"] if t["function"]["name"] == marker["stage"]],
        tool_choice="auto",
    )
    return result, {**marker, "allow_status_decline": False}
