"""r7. Keep validation at the point of use, including the actual model-facing schema."""

from copy import deepcopy
from difflib import get_close_matches
from pathlib import PurePosixPath

from jsonschema import Draft202012Validator

from . import software_coding_catalog as catalog
from . import software_coding_surface as surface
from .software_context_builder_v230 import compact, object_text

PAGED = {"read_file", "search_file", "list_files", "search_repository"}
RELATIVE = r"^(?!/)(?!.*(?:^|/)(?:\.\.?|\.git)(?:/|$))(?!.*//)(?!.*\/$)[^\\\x00]+$"
TEST_FIELDS = {
    "full": (),
    "pytest": ("targets", "keyword", "markers"),
    "django": ("targets",),
    "sympy": ("targets", "keywords"),
}


def constrain(fn, frontend=None):
    """Apply to both the registered catalog and the specialized, visible subset."""
    name = fn["name"]
    schema = fn["parameters"]
    fields = schema["properties"]
    for field in ("path", "new_path"):
        if field in fields:
            fields[field].update(
                pattern=RELATIVE,
                description="Repository-relative path. No absolute paths, parent components or .git.",
            )
    if name == "read_file":
        schema["not"] = {
            "required": ["start_line", "cursor"],
            "properties": {"cursor": {"type": "string"}},
        }
        fields["cursor"]["description"] = (
            "Copy next_cursor for this file and version only. Omit it with start_line."
        )
    if name in ("run_tests", "run_patch_review_tests") and "selection" in fields:
        selection = fields["selection"]
        props = selection["properties"]
        selection.pop("allOf", None)
        if frontend:
            allowed = {"full", frontend}
            props["kind"]["enum"] = [k for k in props["kind"]["enum"] if k in allowed]
            for field in set(props) - {"kind", *TEST_FIELDS.get(frontend, ())}:
                del props[field]
        variants = []
        for kind in props["kind"]["enum"]:
            extra = [f for f in props if f != "kind" and f not in TEST_FIELDS[kind]]
            if extra:
                variants.append(
                    {
                        "if": {"properties": {"kind": {"const": kind}}},
                        "then": {"not": {"anyOf": [{"required": [f]} for f in extra]}},
                    }
                )
        if variants:
            selection["allOf"] = variants
        if "targets" in props:
            props["targets"]["uniqueItems"] = True
            props["targets"]["items"]["pattern"] = r"^(?![-/])(?!.*(?:^|/)\.\.(?:/|$))[^\\\x00]+$"
        if "keywords" in props:
            props["keywords"]["items"]["pattern"] = r"^[A-Za-z0-9_]{1,100}$"
        selection["description"] = (
            "For the full suite omit selection. Never combine full with targets or filters. For a subset copy the frontend and exact public targets."
        )
    return fn


class Catalog(catalog.Catalog):
    def __init__(self, pool, dynamic):
        super().__init__(pool, dynamic)
        for item in self.sdk:
            constrain(item)
        self.validators = {
            k: Draft202012Validator(constrain(fn)["parameters"]) for k, fn in self.world.items()
        }


def suggestions(target, paths, recent):
    """Rank actual, readable paths only. No substitution or cross-workspace lookup."""
    folder = PurePosixPath(target).parent
    near = [p for p in paths if PurePosixPath(p).parent == folder]
    recent = [p for p in recent if p in paths and PurePosixPath(p).parent == folder]
    return list(
        dict.fromkeys(
            recent[:2] + get_close_matches(target, near or sorted(paths), n=4, cutoff=0.45)
        )
    )[:4]


def scrub(messages, current):
    """Drop obsolete source paging handles only from the projected model history."""
    if not current:
        return
    expired = set()
    patch_calls = set()
    for msg in messages:
        if msg.get("role") == "assistant":
            for call in msg.get("tool_calls") or []:
                fn = call.get("function") or {}
                if (
                    fn.get("name") in PAGED
                    and (object_text(fn.get("arguments")) or {}).get("patch_id")
                    and call.get("id")
                ):
                    patch_calls.add(call["id"])
    for msg in messages:
        if (
            msg.get("role") != "tool"
            or msg.get("name") not in PAGED
            or msg.get("tool_call_id") in patch_calls
        ):
            continue
        packet = object_text(msg.get("content"))
        result = (packet or {}).get("result")
        if not isinstance(result, dict):
            continue
        ref = result.get("source_reference") or {}
        if (
            ref.get("object_id") != current.get("object_id")
            or ref == current
            or result.get("patch_id")
        ):
            continue
        cursor = result.pop("next_cursor", None)
        if not isinstance(cursor, str) or not cursor:
            continue
        expired.add(cursor)
        for k in ("continue_read", "continue_search", "continue_list"):
            result.pop(k, None)
        result["paging_expired"] = "Historical source. Read the current version without a cursor."
        msg["content"] = compact(packet)
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            if fn.get("name") not in PAGED:
                continue
            args = object_text(fn.get("arguments"))
            if (
                args
                and not args.get("patch_id")
                and isinstance(args.get("cursor"), str)
                and args["cursor"] in expired
            ):
                args.pop("cursor")
                fn["arguments"] = compact(args)


def wire(shown, body, snapshots, state, limit):
    surface.project(shown, body, snapshots, state, limit)
    for tool in shown["tools"]:
        constrain(tool["function"], state.get("frontend"))
    ctx = body["decision_context"]
    msgs = shown["messages"]
    scrub(msgs[:-1], ctx.get("workspace", {}).get("version"))
    if state.get("recent"):
        ctx["recent_existing_paths"] = state["recent"]
    if state.get("repair_order"):
        ctx["repair_order"] = deepcopy(state["repair_order"])
        ctx["priority_work"] = (
            "Use the bound evidence and expected product in repair_order. Choose the technical method. A rejected action made no change."
        )
    msgs[-1]["content"] = compact(body)
