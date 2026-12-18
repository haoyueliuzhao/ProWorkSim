"""Product dependencies shared by OSA option rendering and atomic preflight.

The implicit consumption of a delegated implementation by its final review is a
directional fact, never an additional gate on implementation, testing or delivery.
"""

FINAL_REVIEW = "verification: independently check and integrate the delegated repair before signing"
BLOCKED = "The proposed prerequisite consumes the very product it would block."


RESUME = "resume_implementation"


def bind_products(plan, work):
    """Compile the public allocation once. Descriptions and role names are not authority."""
    signer = plan["final_signer"]
    for job in plan["packages"]:
        inputs = []
        if not job["scope"] and job["owner"] == signer:
            inputs = sorted(
                p["id"]
                for p in plan["packages"]
                if p["scope"]
                and p["owner"] != signer
                and p["recipient"] == signer
                and set(p["scope"]) <= set(job["requirement_refs"])
            )
        kind = "implementation" if job["scope"] else ("final_review" if inputs else "support")
        work[job["id"]].update(product_kind=kind, consumes=inputs)


def eligible(work, task, available, ended):
    job = work[task]
    if (
        job.get("product_kind") != "implementation"
        or job.get("completed")
        or job.get("file_scope")
        or job.get("children")
        or job["owner"] not in ended
        or any(not work.get(d, {}).get("completed") for d in job.get("dependencies", ()))
    ):
        return set()
    return set(available) - ended - {job["owner"], job.get("reviewer")}


def takeovers(graph, w, rt, work, available, signer):
    ended = set(rt.work_ended) | set(rt.stopped)
    for tid in work:
        for dst in sorted(eligible(work, tid, available, ended)):
            ops = [
                graph.op("OWNER", member=dst, task=tid, role=RESUME),
                graph.op("TURN", member=dst),
            ]
            change = graph.candidate(
                ops,
                dst,
                signer,
                "Continue unfinished implementation in own workspace. Only published versions can be reused.",
            )
            change.update(
                base_version=w.control()["version"],
                target_version=w.control()["version"] + len(ops),
                reserved_worker_actions=[dst],
            )
            try:
                graph.validate(w, rt, "O-DYNAMIC", change)
            except ValueError:
                continue
            yield graph.sha(ops)[:16], change


def review_inputs(work):
    """Resolve only the controller's delegated-final-review contract, never worker prose."""
    edges = {}
    for reviewer, job in work.items():
        if "consumes" in job:
            live = [k for k in job["consumes"] if k in work and not work[k].get("completed")]
            if live and not job.get("completed"):
                edges[reviewer] = sorted(live)
            continue
        # Historical v330/v331 replay only. New plans carry typed consumption edges.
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
