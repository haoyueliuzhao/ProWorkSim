"""Replay four failed worker calls without calling the model or executing its arguments."""

import json
from pathlib import Path
from jsonschema import Draft202012Validator
from proworksim import software_repair_tools as tools

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "runs/local-v333r4/generation/Q-D"
OUT = ROOT / "artifacts/coding-surface-r7"
CASES = [
    ("7233", 57, "690213dc2a414052a90b6b9af45257d2"),
    ("7233", 88, "1287b3d776574e019768c773b6abec41"),
    ("14531", 54, "e36bede501b24ecc94e178b92ef77c10"),
    ("14531", 72, "60eeeb235e6b41a7a24dc89c02fa90ed"),
]


def load(p):
    return json.loads(p.read_bytes())


def replay(iid, step, request):
    ep = next(GEN.glob("*-" + iid)) / "episode"
    p = ep / "api" / request
    w = load(p / "http_request.raw")
    c = load(p / "http_response.raw")["choices"][0]["message"]["tool_calls"][0]["function"]
    fn = next(t["function"] for t in w["tools"] if t["function"]["name"] == c["name"])
    args = json.loads(c["arguments"])
    ctx = json.loads(w["messages"][-1]["content"])["decision_context"]
    old = Draft202012Validator(fn["parameters"])
    assert old.is_valid(args) and ctx.get("priority_work")
    tools.constrain(fn, ctx["public_tests"]["frontend"])
    validator = Draft202012Validator(fn["parameters"])
    row = dict(
        task=ep.parent.name,
        step=step,
        request=request,
        action=c["name"],
        old_schema_accepted=True,
        new_schema_accepted=validator.is_valid(args),
    )
    if step == 57:
        assert args["cursor"] in str(w["messages"])
        tools.scrub(w["messages"][:-1], ctx["workspace"]["version"])
        assert args["cursor"] not in str(w["messages"])
        assert validator.is_valid({k: v for k, v in args.items() if k != "cursor"})
        row["stale_cursor_removed"] = True
    elif step == 88:
        # This panel changed only a separate test file before this read.
        paths = load(ep / "actor/initial-tree.json")["files"]
        recent = []
        for msg in reversed(w["messages"]):
            if msg["role"] == "tool" and msg.get("name") == "read_file":
                r = (tools.object_text(msg.get("content")) or {}).get("result") or {}
                if r.get("source_reference") == ctx["workspace"]["version"] and r.get("path"):
                    recent.append(r["path"])
        assert args["path"] not in paths
        row["existing_paths"] = tools.suggestions(args["path"], paths, recent)
        assert "xarray/core/rolling.py" in row["existing_paths"]
    elif step == 54:
        assert validator.is_valid(dict(args, path="src/existing.py"))
    elif step == 72:
        assert validator.is_valid(dict(selection=dict(args["selection"], kind="sympy")))
        assert validator.is_valid(dict(selection=dict(kind="full")))
    assert row["new_schema_accepted"] == (step == 88)
    return row


if __name__ == "__main__":
    result = [replay(*case) for case in CASES]
    OUT.mkdir(exist_ok=True)
    (OUT / "four-rejections.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
