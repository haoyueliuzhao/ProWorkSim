"""Check emitted actions on the original tree without executing any generated code."""

import ast
import json
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paired_repair_probe import (
    CASES,
    OUT,
    WORK,
    GEN,
    load,
    prepare,
    PLAN,
    SEEDS,
    compact,
    sha256,
)
from proworksim.software_benchmark_tooling_v117 import SoftwareCollaborationWorld
from proworksim.software_worker_feedback import page_request
from proworksim.software_coding_surface import normalize
from proworksim.software_benchmark_world_v054 import _safe_path
from proworksim.software_organization_world_v223_1 import library
from jsonschema import Draft202012Validator


class Tree(SoftwareCollaborationWorld):
    """Bind only the source projection. Discard events and do not persist any edits."""

    def __init__(self, tree, ref):
        self.tree = tree
        self.ref = ref
        self.local = {"case": {"file_policy": {"readonly_paths": [], "readonly_prefixes": []}}}

    def _bundle(self, actor, *, patch_id=None, write=False):
        if patch_id:
            raise NotImplementedError
        return {"artifact_id": self.ref["object_id"]}, self.ref["version_id"], self.tree

    def _software(self):
        return self.local

    def _event(self, *a, **kw):
        pass


def assess(w, tree, n, entry, call):
    fn = call["function"]
    name = fn["name"]
    try:
        args = json.loads(fn["arguments"])
    except (TypeError, ValueError):
        return dict(tool=name, status="invalid", reason="malformed JSON")
    if not isinstance(args, dict):
        return dict(tool=name, status="invalid", reason="not an object")
    spec = next((s["function"] for s in w["tools"] if s["function"]["name"] == name), None)
    brief = dict(
        tool=name,
        params={
            k: args[k]
            for k in ("path", "start_line", "max_lines", "selection", "path_prefix")
            if k in args
        },
        cursor=bool(args.get("cursor")),
    )
    if not spec or not Draft202012Validator(spec["parameters"]).is_valid(args):
        return dict(**brief, status="invalid", reason="schema")
    files = tree["files"]
    path = args.get("path")
    dc = json.loads(w["messages"][-1]["content"])["decision_context"]
    reader = Tree(tree, dc["workspace"]["version"])
    direct = False
    try:
        if args.get("patch_id") or args.get("evidence_id"):
            raise NotImplementedError
        if name in ("read_file", "search_file", "search_repository", "list_files"):
            if name == "search_repository" and args.get("cursor"):
                raise NotImplementedError
            args = normalize(reader, "actor", name, args)
            if name == "read_file":
                args = page_request(args)
            page = getattr(reader, "_action_" + name)("actor", "project", **args)
            if name in ("search_repository", "list_files"):
                hits = page.get("matches", page.get("files", []))
                brief["first_page_matches"] = len(hits)
                brief["shows_rolling_path"] = any(
                    x["path"] == "xarray/core/rolling.py" for x in hits
                )
                brief["complete"] = page["complete"]
            if name in ("read_file", "search_file"):
                brief["nonempty"] = bool(page.get("text") or page.get("matches"))
                if n == 57 and name == "read_file" and path == "xarray/core/rolling.py":
                    offset = sum(map(len, files[path].splitlines(keepends=True)[:329]))
                    brief["includes_line_330"] = (
                        page["start_character"] <= offset < page["end_character"]
                    )
                direct = path == "xarray/core/rolling.py" and (
                    n == 88 or (n == 57 and name == "read_file")
                )
        elif name == "delete_file":
            _safe_path(path)
            if path not in files:
                raise ValueError("missing file to delete")
        elif name in ("create_file", "write_file", "replace_file"):
            _safe_path(path)
            if name == "create_file":
                if path in files:
                    raise ValueError("existing file")
                if n == 54 and path.endswith(".py"):
                    try:
                        code = ast.parse(args["text"])
                        direct = bool(code.body) and "sympy" in args["text"].lower()
                    except SyntaxError:
                        pass
            else:
                old = reader._text_entry(tree, path)
                if name == "replace_file" and (
                    not args["old"] or old.count(args["old"]) != 1 or args["old"] == args["new"]
                ):
                    raise ValueError("replacement not unique or unchanged")
                if name == "write_file" and old == args["text"]:
                    raise ValueError("unchanged")
        elif name == "locate_work" and not args.get("task_id"):
            if not args["query"].strip():
                raise ValueError("empty query")
        elif name == "run_tests":
            _, s = library.selected_entry(
                entry, args.get("selection"), files=files, entry_metadata=tree["entry_metadata"]
            )
            direct = (
                n == 72 and s["kind"] == "sympy" and "test_bug_repro.py" in s.get("targets", [])
            )
        else:
            raise NotImplementedError
    except ValueError as exc:
        return dict(**brief, status="invalid", reason=str(exc)[:106])
    except NotImplementedError:
        return dict(**brief, status="unverified")
    return dict(**brief, status="direct" if direct else "other")


def main():
    plan = load(OUT / "plan.json")
    rows = []
    controls = []
    for iid, n, key in CASES:
        tree, variants = prepare(iid, n, key)
        ep = next(GEN.glob("*-" + iid)) / "episode"
        entry = load(ep / "prepared/role-public-test-selection.json")["entry"]
        old = load(next(GEN.glob("*-" + iid)) / "episode/api" / key / "http_response.raw")[
            "choices"
        ][0]["message"]["tool_calls"][0]
        for arm in PLAN["arms"]:
            result = assess(variants["before", arm], tree, n, entry, old)
            assert result["status"] == "invalid", result
            controls.append(dict(step=n, arm=arm, **result))
        for phase, arm in variants:
            for seed in SEEDS:
                k = f"{iid}-{n}-{phase}-{seed}-{arm}"
                d = WORK / "calls" / k
                if not (d / "response.json").is_file():
                    continue
                w = load(d / "request.json")
                assert sha256(compact(w).encode()).hexdigest() == plan["inputs"][k]
                response = load(d / "response.json")
                choice = response["choices"][0]
                calls = choice["message"].get("tool_calls") or []
                result = (
                    assess(w, tree, n, entry, calls[0])
                    if len(calls) == 1
                    else dict(status="invalid", reason="not one tool call")
                )
                usage = response["usage"]
                rows.append(
                    dict(
                        id=k,
                        step=n,
                        phase=phase,
                        arm=arm,
                        seed=seed,
                        finish=choice["finish_reason"],
                        input=usage["prompt_tokens"],
                        output=usage["completion_tokens"],
                        **result,
                    )
                )
    print(len(rows), Counter((r["step"], r["phase"], r["arm"], r["status"]) for r in rows))
    for r in rows:
        if r["status"] not in ["direct", "other"]:
            print(r["id"], r.get("tool"), str(r.get("reason"))[:70])
    if len(rows) == len(plan["inputs"]):
        (OUT / "results.json").write_text(
            json.dumps(dict(controls=controls, rows=rows), indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
