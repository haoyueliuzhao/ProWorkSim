"""Read-only indexes over one event stream. IDs are local to a run."""

from .owner_feedback import reactions
from .evidence import check_feedback


def project(task, events, registry):
    items = {}
    bindings = {}
    evidence = {}
    observations = {}
    transfers = {}
    changes = []
    dependencies = []
    organization = []
    inspections = []
    replies = reactions(events)
    for n, e in enumerate(events, 1):
        source = e.get("source_event")
        if e["event_id"] != n or (source is not None and not 0 < source < n):
            raise ValueError("broken event chain")
        kind, m, tree = e["event_type"], e["actor"], e["project_version"]
        item = e.get("work_package")
        status = e["status"]
        target = e.get("target")
        ref = f"E{n}"
        if kind == "assigned":
            items[target] = dict(
                definition=e.get("definition"),
                predecessor=e.get("predecessor"),
                created=n,
                progress=[],
            )
            spec = e.get("definition") or {}
            if spec.get("wait_for", "none") != "none":
                dependencies.append(
                    dict(
                        consumer=target,
                        producer="A",
                        product=spec["wait_for"],
                        source=n,
                        kind="scheduled",
                    )
                )
        elif kind == "organization":
            bindings = e.get("bindings", {})
            organization.append(
                dict(event=n, version=e["organization_version"], owner=target, bindings=bindings)
            )
        elif (
            kind
            in (
                "started",
                "produced",
                "superseded",
                "suspended",
                "abandoned",
                "closed",
                "reopened",
                "session_end",
            )
            and item in items
        ):
            items[item]["progress"].append([n, kind])
        elif kind in ("input_request", "adjustment_request"):
            dependencies.append(
                dict(
                    request=n,
                    kind="member_request",
                    actor=m,
                    source=source,
                    status=status,
                    product=e.get("product"),
                    recipient=target,
                    item=item,
                    basis=e.get("basis"),
                )
            )
        elif kind in ("artifact_review", "check_result"):
            result = e.get("result", e)
            if result.get("tree", tree) != tree:
                raise ValueError("receipt tree mismatch")
            row = dict(
                event=n,
                actor=m,
                item=item,
                tree=tree,
                kind=kind,
                status=status,
                target=result.get("test_target")
                or result.get("target")
                or result.get("invocation"),
                tests=result.get("tests"),
                baseline=result.get("reference"),
            )
            feedback = check_feedback(dict(result, tree=tree))
            row.update(
                counted=feedback["counted"],
                different_status=feedback["different_status"]
                if (result.get("reference") or {}).get("tree") == task.get("base_tree")
                else None,
            )
            evidence[ref] = row
            observations.setdefault(tree, []).append(ref)
            if kind == "artifact_review":
                transfer = transfers[target]
                if transfer["tree"] != tree:
                    raise ValueError("wrong review version")
                transfer["checks"].append(ref)
        elif kind == "action":
            evidence[ref] = dict(
                event=n, kind=kind, actor=m, item=item, tree=tree, tools=e["tools"]
            )
        elif kind == "independent_inspection":
            inspections.append(dict(member=m, event=n, basis=source))
        elif kind == "send":
            fid = e["finding"]
            transfer = dict(
                event=n,
                artifact=e.get("artifact"),
                tree=tree,
                producer=m,
                consumer=target,
                item=item,
                checks=[],
                delivery=[],
                first_owner_response=replies.get(n),
            )
            if e.get("mode") in ("explicit", "automatic_finish"):
                evidence[ref] = dict(
                    kind="claim",
                    actor=m,
                    event=n,
                    tree=tree,
                    item=item,
                    statement=e.get("claim"),
                    reported_basis=e.get("evidence_claim"),
                    basis_event=e.get("basis_event"),
                    reply=e.get("reply_to"),
                )
                transfer["claim"] = ref
                if e.get("reply_to") and e["reply_to"] in transfers:
                    evidence[ref]["responds_to"] = transfers[e["reply_to"]].get("claim")
            transfers[fid] = transfer
        elif kind in (
            "sdk_delivery",
            "presented",
            "attachment_presented",
            "reported_reply",
            "tree_match",
        ):
            transfers[target]["delivery"].append([kind, n])
        elif kind == "artifact_checkpoint" and e.get("finding") in transfers:
            transfers[e["finding"]]["delivery"].append([status, n])
        elif kind in (
            "decision_window",
            "partner_decision",
            "organization_result",
            "partner_skip",
            "partner_resumed",
            "input_binding",
            "wait_cancelled",
            "partner_retired",
            "assignment_presented",
        ):
            changes.append(n)
    return dict(
        task=dict(
            issue=task.get("issue"),
            requirements=task.get("requirements"),
            items=items,
            dependencies=dependencies,
        ),
        evidence=evidence,
        artifact=dict(
            checks_by_tree=observations, transfers=transfers, export=registry.get("export_tree")
        ),
        organization=dict(
            history=organization, active=bindings, events=changes, inspections=inspections
        ),
    )


def validate_restore(t):
    org = project(t.task, t.events, t.registry)["organization"]
    if (
        org["active"] != t.package
        or org["history"][-1]["version"] != t.graph_version
        or set(t.package) != set(t.plan["work"])
        or set(t.package) & t.closed
    ):
        raise ValueError("stale assignment at resume")
    definitions = {e["target"]: e["definition"] for e in t.events if e["event_type"] == "assigned"}
    for m, key in t.package.items():
        if definitions[key] != t.plan["work"][m] or t.work[key]["definition"] != definitions[key]:
            raise ValueError("work changed after checkpoint")
    for fid, msg in t.messages.items():
        sent = t.events[msg["sent"] - 1]
        if (
            sent.get("finding") != fid
            or sent["project_version"] != msg["tree"]
            or sent["target"] != msg["recipient"]
            or sent["actor"] != msg["author"]
        ):
            raise ValueError("invalid restored finding")
