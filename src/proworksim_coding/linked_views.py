"""Rebuild task, evidence, artifact and organization views from the same native event IDs.

Only the offline reader accepts reviewed links or an official grade. No scorer data is
available to the runtime caller. All IDs are local to one run.
"""

from collections import defaultdict
from .evidence import check_feedback


def fingerprint(e):
    r = e.get("result", e)
    target = r.get("test_target") or r.get("target") or r.get("invocation")
    return (
        e["actor"],
        e["work_package"],
        e["project_version"],
        target,
        r.get("invocation"),
        r.get("method"),
        (r.get("reference") or {}).get("tree"),
    )


def build(task, events, registry, *, outcome=None, annotations=()):
    reqs = task["requirements"]
    task_nodes = {
        k: dict(
            type="Requirement",
            description=v,
            acceptance_criteria=task.get("acceptance_criteria", {}).get(k, []),
            status="OPEN",
            source="public_issue",
        )
        for k, v in reqs.items()
    }
    task_nodes["C1"] = dict(
        type="Constraint",
        constraint_type="runtime",
        description="Isolated checkouts, no network, shared token budget",
    )
    evidence = {}
    products = {}
    org = {}
    edges = {key: [] for key in ("task", "evidence", "artifact", "organization")}

    def edge(graph, kind, start, end, event):
        edges[graph].append(dict(type=kind, source=start, target=end, event=event))

    def snapshot(tree, author):
        if not tree:
            raise ValueError("missing snapshot")
        key = "tree:" + tree
        node = products.setdefault(
            key, dict(type="Snapshot", tree_hash=tree, creator=author, workspaces=[])
        )
        if author in ("A", "B","C","D") and author not in node["workspaces"]:
            node["workspaces"].append(author)
        return key

    base = snapshot(task["base_tree"], "base")
    live = {}
    assignment = {}
    seen = defaultdict(set)
    access = {}
    latest = {}
    before = {}
    current = {}
    checks = {}
    attempts = {}
    claims = {}
    sent = {}
    blocks = []
    history = []
    opened = next(
        (r.get("graph", {}).get("work", {}) for r in events if r["event_type"] == "opening"),
        {},
    )

    def assign(m, key, definition, n, version):
        refs = definition.get("requirement_refs") or (
            [definition["requirement"]] if definition.get("requirement") else list(reqs)
        )
        if not set(refs) <= reqs.keys():
            raise ValueError("unknown requirement")
        org.setdefault(
            m,
            dict(
                type="Agent",
                model=task.get("model"),
                status="ACTIVE",
                budget=task.get("team_tokens"),
                budget_scope="shared",
            ),
        )
        if m in live:
            if task_nodes[live[m]]["status"] != "DONE":
                task_nodes[live[m]]["status"] = "CANCELLED"
            org[assignment[m]]["status"] = "ENDED"
        a = "AS:" + key
        waiting = definition.get("wait_for", "none") != "none"
        live[m] = key
        assignment[m] = a
        org[m]["status"] = "WAITING" if waiting else "ACTIVE"
        task_nodes[key] = dict(
            type="WorkItem",
            objective=definition.get("objective"),
            expected_output=definition.get("expected_output"),
            status="BLOCKED" if waiting else "OPEN",
            priority="normal",
            requirements=refs,
            source_event=n,
        )
        for r in refs:
            edge("task", "DECOMPOSES", r, key, n)
            edge("task", "ADDRESSES", key, r, n)
        edge("task", "CONSTRAINED_BY", key, "C1", n)
        org[a] = dict(
            type="Assignment",
            work_item=key,
            version=version,
            status=org[m]["status"],
            action_budget=definition.get("max_tokens"),
        )
        edge("organization", "ASSIGNED_TO", m, a, n)
        if m != "A":
            edge("organization", "DELIVERS_TO", a, "A", n)
            if waiting:
                edge("organization", "DEPENDS_ON", a, assignment["A"], n)
                edge("task", "DEPENDS_ON", key, live["A"], n)
                org[a]["wait_for"] = definition["wait_for"]
                org[a]["deadline"] = definition.get("deadline")
        for idx, ref in enumerate(definition.get("inputs", ["issue", "BASE"])):
            b = f"I{n}.{idx}"
            org[b] = dict(
                type="InputBinding",
                ref=ref,
                access_mode="inspect" if ref.startswith("F") else "read",
            )
            edge("organization", "HAS_INPUT", a, b, n)

    def finish(m, status):
        if m in live:
            item = task_nodes[live.pop(m)]
            if item["status"] != "DONE":
                item["status"] = status
            org[assignment.pop(m)]["status"] = "ENDED"
            org[m]["status"] = "ENDED"

    for n, e in enumerate(events, 1):
        src = e.get("source_event")
        if e["event_id"] != n or (src is not None and not 0 < src < n):
            raise ValueError("event order")
        tag, m, tree, dest, status = (
            e["event_type"],
            e["actor"],
            e["project_version"],
            e["target"],
            e["status"],
        )
        v = e["organization_version"]
        item = live.get(m)
        key = f"E{n}"
        if tag == "assigned":
            current.setdefault(m, task["base_tree"])
            assign(m, dest, e.get("definition", opened.get(m, {})), n, v)
        elif tag == "partner_reassigned" and "assignment" in e:
            # Historical protocol reused P2. The alias identifies this event only.
            assign("B", f"old@{n}", e["assignment"], n, v)
            history.append(dict(event=n, version=v, active=dict(assignment), reconstructed=True))
        elif tag=="owner_focus" and m in assignment:
            org[assignment[m]]["priority"]=e["focus"]
            org[assignment[m]]["priority_tree"]=tree
        elif tag == "pool_input" and m in assignment:
            if live[m] != e["assignment"]:
                raise ValueError("wrong input binding")
            binding = f"I{n}.route"
            org[binding] = dict(type="InputBinding", ref=dest, access_mode="inspect")
            edge("organization","HAS_INPUT",assignment[m],binding,n)
        elif tag == "organization":
            history.append(dict(event=n, version=v, active=dict(assignment)))
        elif tag in ("abandoned", "session_end", "partner_retired"):
            finish(
                "B" if tag == "partner_retired" else m,
                "DONE" if status == "finished" else "CANCELLED",
            )
        elif tag == "partner_standby" and m in assignment:
            org[m]["status"] = org[assignment[m]]["status"] = "WAITING" if status=="waiting" else "STANDBY"
            if status=="waiting":
                edge("organization","DEPENDS_ON",assignment[m],assignment["A"],n)
        elif tag=="pool_resumed" and m in assignment:
            org[m]["status"]=org[assignment[m]]["status"]="ACTIVE"
        elif tag=="assignment_result" and m in assignment:
            org[assignment[m]]["result_event"]=n
            org[assignment[m]]["result_status"]=status
            task_nodes[live[m]]["return_status"]=status
        elif tag == "assignment_presented":
            a = f"ACCESS{n}"
            access[a] = dict(
                actor=m,
                request=e.get("request"),
                event=n,
                assignment=assignment.get(m),
                known_before=sorted(seen[m]),
                bound=e.get("inputs"),
                readable=e.get("available"),
                observed=e.get("access"),
                historical="access" not in e,
            )
            latest[m] = a
            if item and task_nodes[item]["status"] == "OPEN":
                task_nodes[item]["status"] = "ACTIVE"
        elif tag in ("presented", "attachment_presented", "review_presented"):
            seen[m].add(dest)
            if m in latest and e.get("request") == access[latest[m]]["request"]:
                access[latest[m]].setdefault("presented", []).append(dest)
        elif tag == "action":
            if m in assignment and org[assignment[m]].get("priority_tree") not in (None,tree):
                org[assignment[m]].pop("priority",None)
                org[assignment[m]].pop("priority_tree",None)
            before[m] = current.get(m, task["base_tree"])
            current[m] = tree
            snapshot(tree, m)
            if item and task_nodes[item]["status"] == "OPEN":
                task_nodes[item]["status"] = "ACTIVE"
        elif tag == "produced" and item:
            task_nodes[item]["status"] = "CANDIDATE"
        elif tag in ("input_request", "adjustment_request"):
            blocks.append(
                dict(
                    event=n,
                    source=src,
                    actor=m,
                    producer=dest,
                    status=status,
                    basis=e.get("basis"),
                    product=e.get("product"),
                )
            )
        elif tag == "export":
            products["export"] = dict(
                type="Export",
                snapshot_id=snapshot(tree, m),
                digest=e["digest"],
                source_event=n,
            )
        elif tag == "delivery_state" and status == "DELIVERED":
            products["delivery"] = dict(
                type="Delivery",
                submitter=m,
                snapshot_id=snapshot(tree, m),
                source_event=n,
                official_result=None if not outcome else outcome.get("code"),
            )
            edge("artifact", "DELIVERED_AS", snapshot(tree, m), "delivery", n)
            if item:
                task_nodes[item]["status"] = "DONE"
        # Historical traces also used DELIVERY_BLOCKED for a temporary
        # clarification. Only the post-export event carries the sealed digest.
        if tag == "delivery_state" and (
            status in ("DELIVERED", "BUDGET_EXHAUSTED", "INTERRUPTED", "EMPTY_SUBMISSION")
            or (status == "DELIVERY_BLOCKED" and e.get("digest"))
        ):
            for member in tuple(live):
                finish(
                    member,
                    "DONE" if status == "DELIVERED" and member == "A" else "CANCELLED",
                )
        if tag == "send":
            sent[e["finding"]] = e
            if e.get("mode") in ("explicit", "automatic_finish","pool_route"):
                products[f"report:{n}"] = dict(
                    type="Report",
                    snapshot_id=snapshot(tree,m),
                    provenance=e.get("provenance"),
                    origin=e.get("origin_finding"),
                    content=e.get("claim"),
                    author=m,
                    source_event=n,
                    finding=e["finding"],
                )
        if tag == "artifact_checkpoint" and status in ("applied", "integrated"):
            msg = sent[e["finding"]]
            if status == "applied":
                edge(
                    "artifact", "APPLIED_TO", "patch:" + msg["artifact"], snapshot(before[m], m), n
                )
            else:
                edge(
                    "artifact",
                    "MERGED_INTO",
                    snapshot(msg["project_version"], msg["actor"]),
                    snapshot(tree, m),
                    n,
                )
            edge("evidence", "ADOPTED_BY", "patch:" + msg["artifact"], m, n)
        common = dict(
            author=m,
            task_id=item,
            source_event=n,
            access_snapshot=latest.get(m),
            independence="UNKNOWN",
            requirement_refs=task_nodes[item]["requirements"] if item else [],
            input_artifacts=["tree:" + tree] if tree else [],
        )
        if tag == "action":
            common["input_artifacts"] = ["tree:" + before[m]]
            evidence[key] = dict(
                **common,
                type="Observation",
                status="OBSERVED",
                content=dict(tools=e["tools"], exits=e.get("exit_codes")),
            )
        elif tag == "send" and e.get("mode") in ("explicit", "automatic_finish","pool_route"):
            text = e.get("claim")
            if e.get("origin_finding"):
                common["task_id"]=e["work_package"]
                common["requirement_refs"]=task_nodes[e["work_package"]]["requirements"]
            evidence[key] = dict(
                **common,
                type="Claim",
                content=text,
                status="ASSERTED",
                confidence=e.get("confidence"),
                basis=e.get("evidence_claim"),
            )
            if text:
                ident = (tree, " ".join(text.lower().split()))
                if ident in claims:
                    edge("evidence", "DUPLICATES", key, claims[ident], n)
                claims.setdefault(ident, key)
            edge("evidence", "DERIVED_FROM", key, f"report:{n}", n)
        elif tag in ("check_result", "artifact_review"):
            r = e.get("result", e)
            if r.get("tree", tree) != tree or (
                tag == "artifact_review" and sent[dest]["project_version"] != tree
            ):
                raise ValueError("receipt snapshot mismatch")
            info = check_feedback(dict(r, tree=tree))
            ident = fingerprint(e)
            run = f"T{n}"
            blocked = status in {"invalid_target", "not_run", "discovery", "rejected"}
            products[run] = dict(
                type="TestAttempt" if blocked else "TestRun",
                requirement_scope=e.get("requirement_scope",[]),
                probe_blob=r.get("probe_blob"),
                coverage="unconfirmed",
                target=ident[3],
                snapshot_id=snapshot(tree, None),
                exit_code=r.get("exit_code"),
                case_count=r.get("tests"),
                result=status,
                source_event=n,
                invocation=r.get("invocation"),
            )
            if r.get("import_issue"):
                products[run]["import_issue"] = r["import_issue"]
            if r.get("load_failure"):
                products[run]["load_failure"] = r["load_failure"]
            if not blocked:
                edge("artifact", "TESTED_ON", run, snapshot(tree, None), n)
            ref = r.get("reference") or {}
            if ref.get("tree"):
                rid = run + ".base"
                products[rid] = dict(
                    type="TestRun",
                    target=ident[3],
                    snapshot_id=snapshot(ref["tree"], None),
                    result=ref.get("status"),
                    case_count=ref.get("tests"),
                    exit_code=ref.get("exit_code"),
                    source_event=n,
                )
                edge("artifact", "TESTED_ON", rid, snapshot(ref["tree"], None), n)
                if ref.get("load_failure"):
                    products[rid]["load_failure"] = ref["load_failure"]
                products[run]["compared_to"] = rid
            # A repeated run always remains in the cost/attempt log.
            outcome_key = (status, r.get("tests"), ref.get("status"), ref.get("tests"))
            if info["counted"] and ident[3] and ident in checks and checks[ident][0] == outcome_key:
                edge("evidence", "DUPLICATES", run, checks[ident][1], n)
                attempts[run] = checks[ident][1]
                continue
            prior = checks.pop(ident, None)
            evidence[key] = dict(
                **common,
                type="TestEvidence" if info["counted"] else "Observation",
                status="OBSERVED",
                test_run_id=run,
                coverage=ident[3],
                content=info["note"],
                **({"setup_errors": info["setup_errors"]} if info.get("setup_errors") else {}),
            )
            edge("evidence", "DERIVED_FROM", key, run, n)
            if info["counted"] and ident[3]:
                checks[ident] = (outcome_key, key)
                if prior:
                    edge("evidence", "SUPERSEDES", key, prior[1], n)
                if info["different_status"] is not None and ref["tree"] == task["base_tree"]:
                    c = f"CMP{n}"
                    evidence[c] = dict(
                        **common,
                        type="Conclusion",
                        content="Selected checks differ between trees",
                        status="CONFIRMED" if info["different_status"] else "REFUTED",
                    )
                    edge(
                        "evidence",
                        "SUPPORTS" if info["different_status"] else "REFUTES",
                        key,
                        c,
                        n,
                    )
                    if ref.get("status") == "failed":
                        evidence["REP" + str(n)] = dict(
                            common,
                            type="Reproduction",
                            status="REPRODUCED",
                            input=ident[3],
                            observed_result=run + ".base",
                            input_artifacts=[base],
                        )
                        edge("evidence", "DERIVED_FROM", "REP" + str(n), run + ".base", n)
    for k, row in registry.get("items", {}).items():
        if not row.get("files"):
            continue
        patch = "patch:" + k
        products[patch] = dict(
            type="Patch",
            creator=row["author"],
            diff_hash=row["digest"],
            base_snapshot=base,
            source_event=row["created"],
            artifact=k,
        )
        edge("artifact", "BASED_ON", patch, base, row["created"])
        edge(
            "artifact",
            "PRODUCES",
            patch,
            snapshot(row["tree"], row["author"]),
            row["created"],
        )
    for fid, e in sent.items():
        products[fid] = dict(
            type="Transfer",
            artifact_ref=("patch:" + e["artifact"])
            if e.get("has_patch")
            else f"report:{e['event_id']}",
            source_event=e["event_id"],
            recipient=e["target"],
            tree=e["project_version"],
        )
    for product in products.values():
        if product["type"] == "Transfer" and product["artifact_ref"] not in products:
            product["artifact_ref"] = None
    for x in evidence.values():
        if x["type"] in ("TestEvidence", "Conclusion") and x["input_artifacts"] != [
            "tree:" + current.get("A", "")
        ]:
            x["original_status"] = x["status"]
            x["status"] = "STALE"
    for row in annotations:
        a, b, kind = row["source"], row["target"], row["type"]
        if (
            not row.get("reviewer")
            or kind not in {"INDEPENDENT_OF", "SUPPORTS", "REFUTES", "ADOPTED_BY", "DUPLICATES"}
            or a not in evidence
            or b not in {*evidence, *org, *reqs}
        ):
            raise ValueError("invalid offline review")
        edges["evidence"].append(dict(row))
    return dict(
        task=dict(nodes=task_nodes, edges=edges["task"], requests=blocks),
        evidence=dict(
            nodes=evidence,
            edges=edges["evidence"],
            access=access,
            duplicate_runs=attempts,
        ),
        artifact=dict(nodes=products, edges=edges["artifact"], outcome=outcome),
        organization=dict(
            nodes=org, edges=edges["organization"], history=history, active=assignment
        ),
    )
