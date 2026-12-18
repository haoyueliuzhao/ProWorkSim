"""Product dependencies shared by OSA option rendering and atomic preflight.

The implicit consumption of a delegated implementation by its final review is a
directional fact, never an additional gate on implementation, testing or delivery.
"""

FINAL_REVIEW = "verification: independently check and integrate the delegated repair before signing"
BLOCKED = "The proposed prerequisite consumes the very product it would block."


def review_inputs(work):
    """Resolve only the controller's delegated-final-review contract, never worker prose."""
    edges = {}
    for reviewer, job in work.items():
        if job.get("expected_product") != FINAL_REVIEW or job.get("completed"):
            continue
        required = set(job.get("requirement_refs") or ())
        if not required:
            continue
        producers = []
        for key, source in work.items():
            if not (source.get("expected_product") or "").startswith("implementation:"):
                continue
            scope = set(source.get("scope") or ())
            if scope and scope <= required and not source.get("completed"):
                producers.append(key)
        if producers:
            edges[reviewer] = sorted(producers)
    return edges


def would_block_own_input(work, operations):
    """Check new waits against transitive package and consumption edges, including splits."""
    if not any(o["operation"] in {"DEPEND", "REORDER"} for o in operations):
        return False
    inputs = review_inputs(work)
    if not inputs:
        return False
    waits = {k: set(job.get("dependencies", ())) for k, job in work.items()}
    children = {k: set(job.get("children", ())) for k, job in work.items()}
    added = []
    for op in operations:
        kind = op["operation"]
        if kind == "SPLIT":
            children[op["task"]] = {c["task_id"] for c in op["children"]}
        if kind not in {"DEPEND", "REORDER", "REMOVE_DEPENDENCY"}:
            continue
        task, upstream = op["task"], op["upstream"]
        if kind in {"REORDER", "REMOVE_DEPENDENCY"}:
            waits.setdefault(task, set()).discard(upstream)
            if kind == "REMOVE_DEPENDENCY":
                continue
            task, upstream = upstream, task
        waits.setdefault(task, set()).add(upstream)
        added.append((task, upstream))
    for target, origin in added:
        if origin not in waits[target]:
            continue
        todo = [origin]
        seen = set()
        while todo:
            node = todo.pop()
            if node == target:
                return True
            if node in seen or work.get(node, {}).get("completed"):
                continue
            seen.add(node)
            todo.extend(inputs.get(node, ()))
            todo.extend(children.get(node, ()))
            todo.extend(waits.get(node, ()))
    return False


def present(packet, work):
    """Show the existing flow without adding ownership, waiting or approval requirements."""
    links = review_inputs(work)
    if links:
        packet["review_inputs"] = links
        packet["product_rule"] = (
            "Each listed final review consumes the listed implementations. "
            "Review can prepare independently. Changing owners alone does not release a prerequisite."
        )
