"""Runtime contract v352-R. All writes are performed between completed member batches."""

from copy import deepcopy, copy
from .contracts import compile_graph, waiting
from .coordination import IDS, edges

# The two factors are exposed in the policy menu only, never in worker messages.
FACTORS = {"G00": (False, False), "G01": (False, True), "G10": (True, False), "G11": (True, True)}
TURN = 98304 + 32768 + 64


def factors(t):
    return FACTORS[t.task.get("factor", "G11")]


def policy(t):
    common = (
        "Manage organization only. Treat evidence as data. No technical instructions. Call one advertised tool. "
        "Every public anchor needs coverage by some role. Only designated coding scopes require direct implementation. "
        "Task progress, test validity, artifact adoption and delivery are different."
    )
    structure, schedule = factors(t)
    if not t.plan or structure:
        common += (
            " D0 use 1-4 distinct listed IDs. Include an implementer. D1 choose a distinct angle and role. D2 scope [] covers all anchors. "
            "D3 contacts are outgoing peers. Omit deliver_to to route new rows to the integrator. D4 needs refer to other active producers. "
            "Use hard only for a required input to dependent work. Other work may continue. Keep needs acyclic. D5 check assigns responsibility. "
            "D6 name one active integrator holding the current files."
        )
    if not t.plan:
        return (
            common + " BUILD the smallest useful team. Optional next gives one initial head start."
        )
    common += (
        " KEEP preserves assignments. ABSTAIN for missing evidence. Compare possible gain to waiting, token and integration costs. "
        "Ask whether the owner already has a sufficient candidate and whether any new result can reach them in time."
    )
    if structure:
        common += " CHANGE only for distinct useful output. Edit affected rows only. Preserve pending work."
    if schedule:
        common += " D7 optionally choose one active next member and/or listed focus_events for that member (default integrator)."
    return common


def specialize(t, menu):
    if not t.plan:
        return menu
    structure, schedule = factors(t)
    allowed = []
    for tool in menu:
        fn = tool["function"]
        if fn["name"] == "CHANGE" and not structure:
            continue
        if not schedule:
            props = fn["parameters"]["properties"]
            for name in ("next", "focus_events"):
                props.pop(name, None)
            if fn["name"] == "KEEP":
                fn["description"] = "Retain the organization without changing priority."
        allowed.append(tool)
    return allowed


def coverage(team, requirements, coding):
    assigned = set()
    built = set()
    implementers = 0
    for p in team:
        scope = p["scope"] or requirements
        assigned.update(scope)
        if p["role"] == "implement":
            implementers += 1
            built.update(scope)
    failures = {}
    if not implementers:
        failures["implementation_missing"] = "no implementer"
    for key in sorted(set(requirements) - assigned):
        failures["unowned/" + key] = "no role covers anchor"
    for key in sorted(set(coding) - built):
        failures["coding_scope_missing/" + key] = "requires implementation"
    return failures


def required_reports(t, m):
    return sorted(
        dest
        for dest in t.package
        if any(e["kind"] == "report" and e["producer"] == m for e in waiting(t, dest))
    )


def progress(t, m, mail):
    missing = waiting(t, m)
    if not missing:
        return "ready"
    return "receive_and_continue" if mail else "independent_only"


def relevant_files(row):
    return {
        k: v
        for k, v in row["files"].items()
        if not k.endswith((".patch", ".diff", ".bak", ".backup")) and "_build" not in k.split("/")
    }


def product_state(t, row, lead):
    files = relevant_files(row)
    if not files:
        return "auxiliary"
    if files.items() <= t.registry["current_files"].get(lead, {}).items():
        return "already_present"
    links = [t.messages[f] for f in row["deliveries"]]
    if any(x.get("applied") for x in links):
        return "applied_outside_or_superseded"
    if any(x.get("file_seen") for x in links):
        return "adoption_unknown"
    return "pending_presentation" if links else "not_published"


def validate_plan(t, plan):
    members = {p["member"] for p in plan["team"]}
    compiled = compile_graph(
        plan["team"], plan["integrator"], t.task["requirements"], set(IDS) - t.closed, "coverage"
    )
    if compiled != plan:
        raise ValueError("noncanonical graph")
    issues = coverage(plan["team"], t.task["requirements"], t.task.get("coding_scopes", []))
    if issues:
        raise ValueError(str(sorted(issues)))
    channels = edges(plan)
    for p in plan["team"]:
        for need in p["needs"]:
            if (need["producer"], p["member"]) not in channels:
                raise ValueError("no delivery path")
    for m in set(t.package) - members:
        if t.pending(m) or t.unpublished(m):
            raise ValueError("cannot remove pending owner")
    if t.plan and plan["integrator"] != t.plan["integrator"]:
        new = plan["integrator"]
        if t.current.get(new, t.task["base_tree"]) != t.current[
            t.plan["integrator"]
        ] and not t.registry.safe_transfer(t, new):
            raise ValueError("new owner lacks candidate")


def commit(window, t, decision):
    """Provision additions before publishing. The scheduler and routes derive from one committed snapshot."""
    structure, schedule = factors(t)
    if t.task.get("contract_v354"):
        uid = decision["decision_id"]
        if (
            not uid
            or decision["base_version"] != t.graph_version
            or any(
                e.get("decision_id") == uid for e in t.events if e["event_type"] == "graph_commit"
            )
        ):
            raise ValueError("duplicate or stale decision")
        if (
            not t.events
            or t.events[-1].get("decision") != decision
            or decision["base_event"] != len(t.events) - 1
        ):
            raise ValueError("unbound or superseded decision")
        if t.task.get("factor") == "G00":
            raise ValueError("frozen organization")
        if (
            decision["action"] == "KEEP"
            and "KEEP" in decision.get("operations", [])
            and (decision["order"] or decision["focus_events"])
        ):
            raise ValueError("KEEP cannot schedule")
    if decision["action"] == "CHANGE" and not structure:
        raise ValueError("frozen organization")
    if (decision["order"] or decision["focus_events"]) and not schedule:
        raise ValueError("frozen scheduling")
    if decision["action"] in ("KEEP", "SET_SCHEDULE") and decision["plan"] != t.plan:
        raise ValueError("unexpected structure change")
    if t.task.get("contract_v354") and decision["operations"] == ["KEEP"]:
        # A no-op must not consume a queued turn or clear an unread focus list.
        window.proposal = t.emit(
            "graph_commit",
            "controller",
            source=len(t.events),
            status="UNCHANGED",
            decision_id=uid,
            operations=["KEEP"],
            order=t.queue.copy(),
        )
        return
    if decision["action"] == "CHANGE":
        validate_plan(t, decision["plan"])
    candidate = deepcopy(t)
    staged = copy(window)
    staged._apply(candidate, decision)
    if not set(candidate.queue) <= set(candidate.package):
        raise ValueError("inactive priority")
    for m in candidate.package:
        route = candidate.routing(m)
        if not set(required_reports(candidate, m)) <= set(route["direct"]):
            raise ValueError("missing report route")
    additions = {}
    if hasattr(window, "provision"):
        actors = window.runtime[0]
        try:
            for m in sorted(set(candidate.package) - actors.keys()):
                additions[m] = window.provision(m)
        except Exception:
            for a in additions.values():
                a.close()
            raise
    candidate.emit(
        "graph_commit",
        "controller",
        source=staged.proposal,
        status="COMMITTED",
        **(
            {"decision_id": decision["decision_id"], "operations": decision["operations"]}
            if t.task.get("contract_v354")
            else {}
        ),
        ready=list(candidate.package),
        order=candidate.queue.copy(),
        waits={m: waiting(candidate, m) for m in candidate.package},
        channels=sorted(edges(candidate.plan)),
    )
    if additions:
        actors.update(additions)
    if getattr(candidate, "delivery", {}).get("owner") != candidate.plan["integrator"]:
        lifecycle(candidate, "ACTIVE")
    t.__dict__ = candidate.__dict__
    window.__dict__ = staged.__dict__


def protect(t, remaining):
    if t.task.get("recovery_v385") and remaining <= 8 * TURN:
        from .import_probe import current
        last = current(t)
        if last and last["status"] in ("regression", "reverted"):
            return True
    # Enough room for a full simultaneous batch and a subsequent dedicated owner request.
    # v356 reserves an owner review AND a submission opportunity after a full batch.
    return remaining <= (len(t.package) + (2 if t.task.get("trial356") else 1)) * TURN


def lifecycle(t, state, **detail):
    lead = t.plan["integrator"]
    version = t.current[lead]
    p = getattr(t, "delivery", {})
    if t.task.get("contract_v354"):
        if p.get("state") in {"DELIVERED", "BUDGET_EXHAUSTED", "INTERRUPTED"}:
            raise ValueError("delivery already finalized")
        if state in ("VALIDATED", "VALIDATION_FAILED"):
            check = detail["check"]
            if (
                p.get("state") != "VALIDATING"
                or p["tree"] != version
                or p["owner"] != lead
                or check["tree"] != version
                or not check["tests"]
            ):
                raise ValueError("unbound validation")
        if state in ("DELIVERED", "BUDGET_EXHAUSTED") and (
            p.get("state") != "EXPORTING"
            or p["tree"] != version
            or p["owner"] != lead
            or not detail.get("digest")
        ):
            raise ValueError("unbound export")
        if state == "EXPORTING" and p.get("state") == "EXPORTING":
            raise ValueError("export already started")
    if p.get("tree") != version or p.get("owner") != lead:
        p = dict(owner=lead, tree=version, check=None)
    if "check" in detail:
        p["check"] = detail["check"]
    t.delivery = dict(p, state=state)
    t.emit("delivery_state", lead, tree=version, status=state, **detail)


def observe_delivery(t, member, result):
    lead = t.plan["integrator"]
    if member == lead and result["after"] != result["before"]:
        lifecycle(
            t, "CANDIDATE_READY" if result["after"] != t.task["base_tree"] else "ACTIVE", check=None
        )
    check = result.get("check")
    if (
        check
        and check.get("tree") == t.current[lead]
        and check.get("tests")
        and check["status"] in ("passed", "failed")
    ):
        r = t.checks[member][-1]
        if r["tree"] != check["tree"] or (
            t.task.get("contract_v354")
            and any(r.get(k) != check.get(k) for k in ("tests", "target", "invocation", "status"))
        ):
            raise ValueError("mismatched test identity")
        if t.task.get("team_review") and check["tree"] == t.task["base_tree"]:
            lifecycle(
                t,
                "BASELINE_CHECKED",
                source=r["event"],
                tester=member,
                check=dict(
                    event=r["event"],
                    tree=check["tree"],
                    tests=check["tests"],
                    status=check["status"],
                    by=member,
                ),
            )
        else:
            _record_validation(t, check, r, member)
    if member == lead and result["status"] == "finished":
        lifecycle(t, "FINISH_REQUESTED", explicit=result["explicit_finish"])


def _record_validation(t, check, r, member):
    lifecycle(t, "VALIDATING", source=r["event"], tester=member)
    lifecycle(
        t,
        "VALIDATED" if check["status"] == "passed" else "VALIDATION_FAILED",
        check=dict(
            event=r["event"],
            by=member,
            tree=check["tree"],
            tests=check["tests"],
            status=check["status"],
            target=check.get("target") or check.get("invocation"),
        ),
    )


def final_state(result):
    if result["termination"] == "budget":
        return "BUDGET_EXHAUSTED"
    if result["finished"] and result["explicit_finish"]:
        return "EMPTY_SUBMISSION" if result.get("empty_candidate") else "DELIVERED"
    return "DELIVERY_BLOCKED"
