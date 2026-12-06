"""Project work and product receipts. Projections never perform a worker action."""

from hashlib import sha256


def same_content(left, right):
    return all(
        left.get(k) and left[k] == right.get(k) for k in ("files_sha256", "entry_metadata_sha256")
    )


def knowledge(world, member, cutoff, evidence_key, usable):
    """Retain the receiver's own observed results and actually presented/read events at the cut."""
    exposure = getattr(world, "confirmed_work_exposure", {}).get(member, {})
    presented = set(exposure.get("read", ())) | set(exposure.get("messages", ()))
    own = set()
    keys = set()
    for event in world.state["software_events"][:cutoff]:
        seq = event["sequence"]
        if event.get("actor_id") == member:
            own.add(seq)
        if seq not in own and seq not in presented:
            continue
        if usable(event):
            keys.add(evidence_key(event))
        elif event["kind"] == "work_message" and event.get("body"):
            keys.add(sha256(event["body"].strip().encode()).hexdigest())
    return dict(
        member=member,
        through_event=cutoff,
        own_sequences=sorted(own),
        presented_sequences=sorted(s for s in presented if s <= cutoff),
        fingerprints=sorted(keys),
        basis="Observed public events and explicit readback. Unrecorded knowledge is unknown.",
    )


def summarize(world, *, history=False, viewer=None):
    work = world.dynamic()["work"]
    archived = world.control().get("archived_packages", {})
    data = world.audit_state()
    rows = {
        t: dict(
            package=t,
            owner=world._task(t)["owner"],
            requirements=list(r.get("requirement_refs", r["scope"])),
            epoch=world.epoch(t),
            state="PENDING",
            milestones={},
            history=[],
            open_blockers=[],
        )
        for t, r in work.items()
    }
    patches = {}
    evidence = {}

    def mark(t, stage, e, **details):
        if t not in rows:
            return
        row = rows[t]
        rec = dict(stage=stage, event=e["sequence"], actor=e["actor_id"], **details)
        if history:
            row["history"].append(rec)
        if e["sequence"] < world.dynamic().get("reopened_at", {}).get(t, 0):
            return
        row["milestones"][stage] = rec
        if stage not in {"REVIEWED", "VERIFIED", "INTEGRATED", "HANDED_OFF"}:
            row["state"] = stage

    for e in world.state["software_events"]:
        kind = e["kind"].rsplit(":", 1)[-1]
        t = e.get("task_id")
        pid = e.get("patch_id")
        ref = e.get("source_reference") or (e.get("identity") or {}).get("source_reference")
        if kind == "task_created":
            mark(t, "PENDING", e)
        elif kind in {"claim", "transfer_accepted", "work_reassigned"}:
            mark(t, "REASSIGN" if e.get("previous_owner") or kind != "claim" else "ASSIGNED", e)
        elif kind == "work_started":
            mark(t, "IN_PROGRESS", e)
        elif kind == "work_reopened":
            mark(t, "REOPEN", e)
        elif kind == "patch_fixed":
            patches[pid] = list(e.get("task_snapshots", {}))
            for target in patches[pid]:
                mark(target, "PRODUCED", e, patch=pid, source=ref)
        elif kind == "handoff":
            for target in patches.get(pid, []):
                mark(target, "HANDED_OFF", e, patch=pid, recipient=e.get("recipient"), source=ref)
        elif kind == "candidate_reviewed":
            for target in e.get("reviewed_tasks", patches.get(pid, [])):
                mark(target, "REVIEWED", e, patch=pid, decision=e["decision"], source=ref)
        elif kind == "product_integrated" and e.get("conflicts") == 0:
            for p in [pid] if pid else e.get("included_patch_ids", []):
                for target in patches.get(p, []):
                    mark(target, "INTEGRATED", e, patch=p, source=ref)
        elif kind == "evidence_completed":
            eid = e.get("evidence_id")
            evidence[eid] = t
            mark(t, "NO_CODE_CHANGE", e, evidence=eid, source=ref)
            mark(t, "PRODUCED", e, evidence=eid, source=ref)
        elif kind == "evidence_reviewed":
            mark(
                evidence.get(e.get("evidence_id")),
                "REVIEWED",
                e,
                decision=e.get("decision"),
                source=ref,
            )
        elif kind == "work_locally_completed":
            c = e["completion"]
            mark(
                t,
                "COMPLETED",
                e,
                source=(c.get("identity") or {}).get("source_reference"),
                patch=c.get("patch_id"),
            )
        elif kind == "submit":
            for p in e.get("included_patch_ids", []):
                for target in patches.get(p, []):
                    mark(target, "INTEGRATED", e, patch=p, source=ref)
    for t, row in rows.items():
        package = work[t]
        completion = package.get("completion") or {}
        target = completion.get("identity") or {}
        if (
            not target
            and row["owner"] in world.available_workers()
            and viewer in (None, row["owner"])
        ):
            target = world.org_current_identity(row["owner"])
        for stage in ("REVIEWED", "HANDED_OFF", "INTEGRATED"):
            item = row["milestones"].get(stage)
            if (
                item
                and item.get("patch")
                and completion.get("patch_id")
                and item["patch"] != completion["patch_id"]
            ):
                del row["milestones"][stage]
        for receipt in data["tests"].values():
            if (
                receipt["execution_status"] != "PASSED"
                or not same_content(receipt, target)
                or receipt["test_sequence"] <= world.dynamic().get("reopened_at", {}).get(t, 0)
            ):
                continue
            for claim in receipt["requirement_claims"]:
                if (
                    not claim.get("oracle_verified")
                    or claim["requirement_id"] not in row["requirements"]
                ):
                    continue
                mark(
                    t,
                    "VERIFIED",
                    world.state["software_events"][receipt["test_sequence"] - 1],
                    requirement=claim["requirement_id"],
                    source=receipt["source_reference"],
                    basis="executed requirement-bound check",
                )
        if completion and world._completion_current(t):
            row["state"] = "COMPLETED"
        elif completion:
            row["state"] = "REOPEN_REQUIRED"
        elif row["milestones"]:
            row["state"] = max(row["milestones"].values(), key=lambda v: v["event"])["stage"]
        if target:
            row["target_source"] = target["source_reference"]
        for dep in world._task(t).get("depends_on", []):
            if dep in work and not world._completion_current(dep):
                row["open_blockers"].append(dict(reason="unfinished_dependency", package=dep))
        for req in world.control().get("channel_requests", {}).values():
            if (
                req["status"] == "pending"
                and t in req.get("tasks", [])
                and not world._work_link(t, req["sender"], req["recipient"])
            ):
                row["open_blockers"].append(dict(reason="ungranted_channel", request=req["id"]))
        if row["open_blockers"] and not completion:
            row["state"] = "BLOCKED"
        if not history:
            row.pop("history")
        else:
            row["history"].sort(key=lambda r: r["event"])
    for event in world.state["software_events"]:
        if event["kind"].endswith(":redundant_package_cancelled") and event["task_id"] in archived:
            t = event["task_id"]
            rows.setdefault(
                t,
                dict(
                    package=t,
                    owner=archived[t]["task"]["owner"],
                    state="CANCEL",
                    requirements=archived[t]["work"]["scope"],
                    replaced_by=event["parent"],
                    milestones={"CANCEL": {"event": event["sequence"], "parent": event["parent"]}},
                    open_blockers=[],
                ),
            )
    return rows


def patch_route(events, fixed, producer, receiver):
    """A native integration can consume a published patch without a separate handoff."""
    if fixed["actor_id"] != producer or producer == receiver:
        return [], []
    patch = fixed["patch_id"]
    subsequent = events[fixed["sequence"] :]
    handed = [
        e
        for e in subsequent
        if e["kind"] == "handoff"
        and e.get("patch_id") == patch
        and e["actor_id"] == producer
        and e.get("recipient") == receiver
    ]
    uses = [
        e
        for e in subsequent
        if e["kind"].rsplit(":", 1)[-1] == "product_integrated"
        and e.get("patch_id") == patch
        and e["actor_id"] == receiver
        and e.get("conflicts") == 0
    ]
    return handed, uses


def archive_product(world, order, event_key):
    """Supplement explicit worker declarations with independently attributable native receipts."""
    data = world.audit_state()
    allocation = data["patch_journal"][order["assignment_id"]]
    before = allocation.get("receiver_before")
    order["receiver_knowledge_before"] = before
    order["counterfactual_gain"] = None
    order["native_products"] = []
    order["existing_patch_routes"] = []
    order["addressed_findings"] = [
        dict(
            sequence=f["sequence"],
            source=f.get("sender_version"),
            stage=f["status"],
            basis="addressed technical report; relevance or causal adoption not established",
        )
        for f in data.get("peer_findings", {}).values()
        if f["sender"] == order["producer_id"]
        and f["recipient"] == order["receiver_id"]
        and f["sequence"] > order["after_sequence"]
        and f.get("task") in order["work_package_ids"]
    ]
    events = world.state["software_events"]
    for fixed in events[: order["after_sequence"]]:
        if fixed["kind"] != "patch_fixed" or not set(fixed.get("task_ids", ())).intersection(
            order["work_package_ids"]
        ):
            continue
        handed, uses = patch_route(events, fixed, order["producer_id"], order["receiver_id"])
        cutoff = (allocation.get("released_at") or {}).get("event", len(events) + 1)
        routes = {
            k: [e["sequence"] for e in rows if order["after_sequence"] < e["sequence"] < cutoff]
            for k, rows in (("handoffs", handed), ("adoptions", uses))
        }
        if any(routes.values()):
            order["existing_patch_routes"].append(
                dict(patch=fixed["patch_id"], formed=fixed["sequence"], **routes)
            )
    if order.get("administrative_change") or allocation["decision"]["product"]["kind"] != "code":
        return order
    for fixed in events[order["after_sequence"] :]:
        if (
            fixed["kind"] != "patch_fixed"
            or fixed["actor_id"] != order["producer_id"]
            or not set(fixed.get("task_ids", [])).intersection(order["work_package_ids"])
        ):
            continue
        # One receipt cannot be attributed to one of several matching live orders by time alone.
        matches = [
            k
            for k, j in data["patch_journal"].items()
            if j.get("status") == "CHANGE"
            and (j.get("expected") or {}).get("producer") == fixed["actor_id"]
            and j.get("after_sequence", 10**18) < fixed["sequence"]
            and set(j.get("bound_packages", [])).intersection(fixed.get("task_ids", []))
        ]
        if (
            matches != [order["assignment_id"]]
            or (allocation.get("released_at") or {}).get("event", 10**18) <= fixed["sequence"]
        ):
            continue
        if allocation.get("target_reference") and allocation["target_reference"] != fixed.get(
            "source_reference"
        ):
            if not (
                allocation.get("target_files_sha256") == fixed.get("files_sha256")
                and allocation.get("target_metadata_sha256") == fixed.get("entry_metadata_sha256")
            ):
                continue
        pid = fixed["patch_id"]
        epochs = allocation.get("bound_epochs")
        if epochs is None or not any(
            world.dynamic().get("artifact_epochs", {}).get(pid, {}).get(t) == epochs[t]
            for t in epochs
            if t in fixed.get("task_ids", ())
        ):
            continue
        handed, uses = patch_route(events, fixed, order["producer_id"], order["receiver_id"])
        tests = [
            r["test_sequence"]
            for r in data["tests"].values()
            if r["execution_status"] == "PASSED"
            and any(
                r["test_sequence"] > u["sequence"]
                and r.get("source_reference") == u["source_reference"]
                and same_content(r, u)
                for u in uses
            )
            and any(
                c.get("oracle_verified")
                and c.get("public_input") == allocation["decision"]["product"]["verification_input"]
                and c.get("expected_result") == allocation["decision"]["product"]["expected"]
                and c["requirement_id"]
                in {
                    q
                    for t in order["work_package_ids"]
                    for w in [world.dynamic()["work"].get(t, {})]
                    for q in w.get("requirement_refs", w.get("scope", []))
                }
                for c in r["requirement_claims"]
            )
        ]
        order["native_products"].append(
            dict(
                patch=pid,
                formed=fixed["sequence"],
                source=fixed["source_reference"],
                handoffs=[e["sequence"] for e in handed],
                adoptions=[e["sequence"] for e in uses],
                verified=tests,
                previously_observed=(event_key(fixed) in before["fingerprints"])
                if before is not None
                else None,
            )
        )
    return order


def exit_blockers(world, member):
    """Beyond native ownership/reviewer/patch checks, preserve outstanding addressed work."""
    from .software_assignment_contract import administrative

    data = world.audit_state()
    done = {p["order"] for p in data.get("products", {}).values()}
    if world.protocol().get("terminal"):
        return []
    done.update(
        o["assignment_id"]
        for o in world.assignment_ledger()
        if any(p["handoffs"] for p in o.get("native_products", []))
    )
    stops = []
    for k, j in data["patch_journal"].items():
        plan = (j.get("decision") or {}).get("product")
        if (
            j["status"] != "CHANGE"
            or not plan
            or j.get("released_at")
            or k in done
            or administrative(j["patch"]["operations"])
            or (j.get("expected") or {}).get("producer") != member
        ):
            continue
        stops.append(dict(reason="outstanding_assignment", order=k))
    for p in data.get("products", {}).values():
        if member == p["receiver"] and not p.get("adoptions") and not p.get("disposition"):
            stops.append(dict(reason="unhandled_addressed_product", product=p["id"]))
    return stops


def dispositions(world, actor):
    data = world.audit_state()
    formed = {p["order"] for p in data.get("products", {}).values()}
    choices = {}
    for key, j in data["patch_journal"].items():
        if (
            j["status"] == "CHANGE"
            and not j.get("released_at")
            and key not in formed
            and (plan := j.get("decision", {}).get("product"))
            and plan["receiver"] == actor
            and (producer := j["expected"]["producer"]) != actor
            and producer in world.available_workers()
        ):
            choices[(key, "release_optional_order")] = producer
    for key, p in data.get("products", {}).items():
        if (
            p["receiver"] == actor
            and not p["adoptions"]
            and not p.get("disposition")
            and p["producer"] in world.available_workers()
        ):
            choices[(key, "decline_product")] = p["producer"]
    return choices


def deliver_disposition(world, actor, args, profile):
    from .software_graph_controller_v228 import PROJECT

    item = args["work_disposition"]
    key = item["id"]
    kind = item["kind"]
    if (
        set(args) - {"recipient", "task_id", "body", "work_disposition"}
        or not item["reason"].strip()
        or dispositions(world, actor).get((key, kind)) != args["recipient"]
    ):
        world.org_reject(
            "Only the current consumer can disposition the specified open order or product to its producer.",
            "invalid_work_disposition",
        )
    data = world.audit_state()
    result = world._tool_project_action(
        actor,
        PROJECT,
        "send_message",
        dict(
            recipient=args["recipient"],
            task_id=args["task_id"],
            body=(args.get("body") or "") + "\n" + kind + " " + key + ": " + item["reason"],
        ),
        profile,
    )
    if seq := result.get("message_sequence"):
        receipt = dict(event=seq, actor=actor, reason=item["reason"])
        if kind == "release_optional_order":
            data["patch_journal"][key]["released_at"] = receipt
        else:
            data["products"][key]["disposition"] = receipt
        result["work_disposition"] = {**item, "event": seq, "required_packages_unchanged": True}
    return result
