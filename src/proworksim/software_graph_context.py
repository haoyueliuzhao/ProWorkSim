"""Within-request references for unchanged subtrees in a member's two graphs."""

from .software_context_builder_v230 import GRAPH_FIELDS, compact, object_text

PROJECT_FIELDS = {
    "projects",
    "delivery_readiness",
    "delivery_status",
    "current_version_test_coverage",
    "workspace_reference",
    "public_test_selection",
}
FIELDS = GRAPH_FIELDS | PROJECT_FIELDS
REF = "same_field_as_observation_at_message"
MIN_BYTES = 192


def graph_context(wire, actor, *, restore=False):
    """Refer only to a literal at the same field path in this actor's visible history."""
    messages = []
    literals = {}
    references = 0

    for index, msg in enumerate(wire["messages"]):
        messages.append(msg)
        content = msg.get("content")
        if not isinstance(content, str):
            continue
        if content.startswith("[Derived private history summary"):
            literals.clear()
        data = object_text(content) if msg["role"] == "user" else None
        if data is None:
            continue
        delta = data.get("observation_delta")
        fields = delta.get("changed") if isinstance(delta, dict) else data.get("observation")
        if not isinstance(fields, dict):
            continue
        if fields.get("actor_id", actor) != actor:
            raise ValueError("Foreign observation")
        full = delta is None
        if full:
            # Keep each T1 snapshot self-contained, including after recovery.
            literals.clear()
        else:
            for key in delta["removed"]:
                for path in [p for p in literals if p[0] == key]:
                    del literals[path]

        def visit(value, path):
            nonlocal references
            if isinstance(value, dict) and REF in value:
                if not restore or set(value) != {REF}:
                    raise ValueError("Reserved graph reference key")
                original_index, _, original = literals[path]
                if type(value[REF]) is not int or original_index != value[REF]:
                    raise ValueError("Invalid graph reference")
                references += 1
                return original
            encoded = compact(value)
            prev = literals.get(path)
            if not restore and not full and prev and prev[1] == encoded:
                references += 1
                return {REF: prev[0]}
            rendered = value
            if isinstance(value, dict):
                rendered = {k: visit(v, (*path, k)) for k, v in value.items()}
            # A referenced aggregate cannot serve as a literal for future references.
            if len(encoded) >= MIN_BYTES and compact(rendered) == encoded:
                literals[path] = (index, encoded, value)
            return rendered

        updates = {k: visit(v, (k,)) if k in FIELDS else v for k, v in fields.items()}
        if updates != fields:
            if full:
                data["observation"] = updates
            else:
                delta["changed"] = updates
            messages[-1] = {**msg, "content": compact(data)}
    return {**wire, "messages": messages}, references


def checked_projection(wire, actor):
    """Only release a projection that expands to this exact authorized T1 wire."""
    try:
        projected, refs = graph_context(wire, actor)
        restored, expanded = graph_context(projected, actor, restore=True)
        if restored != wire or expanded != refs:
            raise ValueError("Graph reference reconstruction failed")
    except (KeyError, ValueError):
        return wire, {"version": 1, "fallback": True, "references": 0}
    return projected, {"version": 1, "fallback": False, "references": refs}
