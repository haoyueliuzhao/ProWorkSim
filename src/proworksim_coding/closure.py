"""v369 read-only projection from the existing task, organization, receipt and artifact records."""

from .reliability import relevant_files
from .artifacts import classify
from .independence import private

GOALS = {
    "explore": "Inspect the public source or behavior independently for the assigned question before taking peer conclusions.",
    "distinguish": "Find a concrete input or caller that distinguishes plausible explanations. A pass shared by both versions does not demonstrate a repair.",
    "implement": "Turn the supported diagnosis into a focused source repair. If a prerequisite is missing, resolve only that specific uncertainty.",
    "challenge": "Check the named version against an uncovered behavior or regression. Prefer the same input on baseline and candidate. Report the result and limitations.",
    "repair": "Address the open failure. Check applicability first. Repair the relevant implementation and repeat the same input on the changed version. Do not dismiss a failure because the tree hash changed.",
    "integrate": "Inspect pending work against the current checkout and integrate useful changes. Preserve working behavior and report unresolved risks.",
}
FINAL = "Make the final submission decision for this checkout. State actual results and unresolved risks. Only finish submits. Use decline to withhold."
ROLES = {
    "owner": "A owns the repair and is the sole integrator and submitter. Peer approval is optional.",
    "peer": "Work independently within your assignment. Return the observed result and limits to A when permitted. A shared file is not integrated automatically.",
}


def bindings(t, m, mail=()):
    if private(t, m):
        return set()
    allowed = {x["id"] for x in mail}
    for e in t.events:
        if (
            e["event_type"] == "pool_input"
            and e["actor"] == m
            and e["work_package"] == t.package[m]
        ):
            allowed.add(e["target"])
    # A is the standing consumer for every partner product. Old peer copies only
    # re-enter the dynamic view on an explicit binding to the current assignment.
    return {
        fid for fid, x in t.messages.items() if x["recipient"] == m and (m == "A" or fid in allowed)
    }


def files_for(t, tree):
    if tree == t.task["base_tree"]:
        return {}
    if tree == t.current["A"] and "A" in t.registry.get("current_files", {}):
        return t.registry["current_files"]["A"]
    for key, row in reversed(list(t.registry["items"].items())):
        if key.startswith("V") and row["tree"] == tree:
            return row["files"]
    return None


def relation(t, old, new):
    if old == new:
        return "same_snapshot", []
    a, b = files_for(t, old), files_for(t, new)
    if a is None or b is None:
        return "scope_unknown", []
    diff = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
    relevant = relevant_files({"files": dict.fromkeys(diff)})
    if diff and not relevant:
        return "auxiliary_only", diff[:5]
    if any(classify(k) == "source" for k in relevant):
        return "source_changed_retest", diff[:5]
    return "no_source_change_confirmed", diff[:5]


def receipt(e, base):
    """Return only recorded fields. A case count cannot establish requirement coverage."""
    r = e.get("result", e)
    old = e["project_version"]
    if (
        not old
        or r.get("tree", old) != old
        or not r.get("tests")
        or r["tests"] <= 0
        or r.get("load_failure")
        or r.get("status") not in ("passed", "failed")
    ):
        return None
    target = r.get("test_target") or r.get("target")
    invocation = r.get("invocation")
    ref = r.get("reference") or {}
    matched = (
        ref.get("tests")
        and ref["tests"] > 0
        and invocation
        and ref.get("invocation") == invocation
        and ref.get("tree") == base
        and old != base
        and not ref.get("load_failure")
        and ref.get("probe_blob") == r.get("probe_blob")
        and ref.get("status") in ("passed", "failed")
    )
    signal = ref["status"] + "_to_" + r["status"] if matched else "single"
    row = dict(
        event=e["event_id"],
        by=e["actor"],
        tree=old,
        target=target,
        input_id=invocation,
        scope=e.get("requirement_scope", []),
        status=r["status"],
        cases=r["tests"],
        signal=signal,
    )
    if e["event_type"] == "artifact_review":
        row["finding"] = e["target"]
    if r.get("probe_blob"):
        row["probe_blob"] = r["probe_blob"]
    if r.get("import_issue"):
        row["import_issue"] = r["import_issue"]
    return row


def tests(t, m, tree, allowed):
    # Separate an outstanding risk from an observed failure of this candidate.
    risks = {}
    seen = {}
    base = t.task["base_tree"]
    for e in t.events:
        kind = e["event_type"]
        if kind not in ("check_result", "artifact_review"):
            continue
        review = kind == "artifact_review"
        if e["actor"] != m and not (review and m in e.get("audience", [])):
            continue
        if review and m != "A" and e["target"] not in allowed:
            continue
        row = receipt(e, base)
        if row is None:
            continue
        old = row["tree"]
        identity = (
            (row["target"], row["input_id"], row.get("probe_blob"))
            if row["input_id"]
            else ("unknown", row["event"])
        )
        seen[old, identity] = row
        if old == base:
            continue
        if row["status"] == "failed":
            risks[old, identity] = row
        else:
            # A pass on a different branch cannot clear an applicable failure.
            for key in list(risks):
                if key[1] == identity and (key[0] == old or old == tree):
                    risks.pop(key)
    active = []
    history = []
    for row in risks.values():
        tag, changed = relation(t, row["tree"], tree)
        if tree == base:
            reason = "reverted_to_base"
        elif tag not in ("same_snapshot", "auxiliary_only"):
            reason = "recheck_before_applying"
        elif row["signal"] == "failed_to_failed":
            reason = "baseline_also_failed"
        elif (
            row.get("import_issue", {}).get("all_failures_identified")
            and row["signal"] != "passed_to_failed"
        ):
            reason = "import_needs_diagnosis"
        else:
            reason = "current_failure"
        (active if reason == "current_failure" else history).append(
            dict(row, applicability=tag, changed_files=changed, priority=reason)
        )
    active.sort(
        key=lambda x: (
            x["signal"] == "passed_to_failed",
            x["applicability"] == "same_snapshot",
            x["event"],
        ),
        reverse=True,
    )
    history.sort(key=lambda x: x["event"], reverse=True)
    current = sorted(
        (r for r in seen.values() if r["tree"] == tree), key=lambda r: r["event"], reverse=True
    )
    board = dict(
        open_failures=active[:3],
        failure_count=len(active),
        current_checks=current[:2],
        pending_rechecks=history[:3],
        recheck_count=len(history),
    )
    if history:
        board["recheck_note"] = (
            "Retain these risks. An earlier failure or an unresolved import does not establish a current product defect. Check relevance to the issue and current source. No mandatory sign-off."
        )
    return board


def handoff(t, member, package):
    """Bounded public observations for the previous assignment. No inferred report."""
    checks = []
    blocker = None
    for e in reversed(t.events):
        if e["actor"] != member or e.get("work_package") != package:
            continue
        if e["event_type"] == "execution_incident" and not blocker:
            blocker = dict(event=e["event_id"], kind=e["status"])
        if e["event_type"] not in ("check_result", "artifact_review"):
            continue
        row = receipt(e, t.task["base_tree"])
        if row:
            checks.append(row)
            if len(checks) == 2:
                break
        elif not blocker:
            blocker = dict(event=e["event_id"], kind=e["status"])
    return dict(
        assignment="AS:" + package,
        member=member,
        receipts=checks,
        latest_limit=blocker,
        scope="Previous assignment only. Verify relevance before using.",
    )


def fresh_handoffs(t):
    """Present a closed assignment once to A without changing the recipient's work."""
    rows = []
    for e in reversed(t.events):
        if e["event_type"] == "context_presented" and e["actor"] == "A":
            break
        if e["event_type"] == "assignment_result" and e.get("handoff"):
            rows.append(dict(event=e["event_id"], status=e["status"], **e["handoff"]))
    return rows[::-1]


def activity(t, m):
    key = t.package[m]
    evs = [e for e in t.events if e["actor"] == m and e["work_package"] == key]
    actions = [e for e in evs if e["event_type"] == "action"]
    steps = [e["event_id"] for e in actions]
    boundary = steps[-3] if len(steps) >= 3 else 0
    evidence = []
    seen = set()
    blocker = 0
    for e in evs:
        tag = e["event_type"]
        r = e.get("result", e)
        if tag == "execution_incident" or (
            tag in ("check_result", "artifact_review")
            and r.get("status")
            in ("probe_error", "invalid_target", "runner_error", "timeout", "no_cases")
        ):
            blocker = e["event_id"]
        if (
            tag == "artifact_checkpoint"
            and e["status"] == "created"
            and relevant_files({"files": dict.fromkeys(e.get("paths", []))})
        ):
            proof = ("change", e["project_version"])
        elif (
            tag in ("check_result", "artifact_review")
            and r.get("tests")
            and r["status"] in ("passed", "failed")
            and not r.get("load_failure")
        ):
            proof = ("test", e["project_version"], r.get("invocation"), r["status"])
        elif tag == "send" and e.get("mode") != "pool_route":
            proof = ("return", e.get("claim"), e["project_version"])
        elif tag == "file_view_attempt" and e.get("path"):
            proof = ("inspection_attempt", e["path"])
        else:
            continue
        if proof in seen:
            continue
        seen.add(proof)
        if e["event_id"] >= boundary:
            evidence.append(dict(kind=proof[0], event=e["event_id"]))
    progress = [x for x in evidence if x["kind"] in ("change", "test", "return")]
    state = (
        "blocked"
        if blocker and (not progress or blocker > progress[-1]["event"])
        else "new_result"
        if progress
        else "investigating"
        if evidence
        else "no_recent_result"
        if actions
        else "starting"
    )
    return dict(
        assignment="AS:" + key,
        steps=len(steps),
        recent_tools=[x["tools"] for x in actions[-3:]],
        signals=evidence[-3:],
        state=state,
        blocker=blocker or None,
    )


def compile_view(t, m, state, route, mail):
    """Resolve a single priority after role and material access have been computed."""
    from .pool import owner_focus

    locked = private(t, m)
    owner = m == "A"
    spec = state["assignment"]
    allowed = bindings(t, m, mail)
    timing = state["coordination"]
    review = state.get("candidate_review")
    tree = review["tree"] if review and review["finding"] in allowed else t.current[m]
    board = (
        tests(t, m, tree, allowed)
        if not locked
        else dict(open_failures=[], failure_count=0, current_checks=[])
    )
    refs = spec.get("requirement_refs") or list(t.task["requirements"])
    board.update(scope=refs, checked_snapshot=tree, assignment=state["assignment_id"])
    # Deterministic selection, not a second state store. Only summaries already presented
    # to this member may reappear. A fresh message still goes through the SDK mailbox.
    board["returns"] = [
        dict(
            finding=f,
            author=x["author"],
            sender_tree=x["tree"],
            claim=x["claim"][:240],
            applied=bool(x.get("applied")),
            source=x.get("provenance"),
        )
        for f, x in t.messages.items()
        if f in allowed and x.get("seen")
    ][-3:]
    focus = owner_focus(t) if owner else None
    no_edit = t.current[m] == t.task["base_tree"]
    if route.get("final_choice"):
        goal = "integrate"
    elif locked:
        goal = "explore"
    elif board["open_failures"] and (owner or spec.get("product") == "patch"):
        goal = "repair"
    elif (
        owner
        and no_edit
        and board.get("pending_rechecks")
        and not any(
            x.get("recipient") == "A" and x.get("seen") and x.get("patch") and not x.get("applied")
            for x in t.messages.values()
        )
    ):
        goal = "implement"
    elif owner and focus:
        goal = {"verify": "challenge", "integrate": "integrate", "implement": "implement"}[focus]
    elif owner and timing.get("delivery_phase") == "owner_review":
        goal = "implement" if no_edit else "integrate"
    elif (
        owner
        and not no_edit
        and board["current_checks"]
        and all(x["signal"] == "passed_to_passed" for x in board["current_checks"])
        and route["audit_phase"] == "integrate"
    ):
        goal = "challenge"
    elif not owner and spec.get("product") == "patch":
        goal = "implement" if no_edit else "challenge"
    elif not owner and review and review["finding"] in allowed:
        goal = "challenge"
    else:
        goal = route["audit_phase"]
    if goal == "repair" and not board["open_failures"]:
        goal = (
            "implement"
            if no_edit
            else ("integrate" if owner and timing.get("owner_window") else "challenge")
        )
    action = FINAL if route.get("final_choice") else GOALS[goal]
    if not owner and not locked and spec.get("product") == "patch":
        action += " Send A the repair using attach_patch=true when ready."
    if not owner and state.get("report_due") and not locked:
        action += " Send A any new result or blocker before further investigation. Do not repeat an earlier report."
    if goal == "challenge" and review and review["finding"] in allowed:
        action += " Use only the exact bound finding in review_targets or a matching checkout."
    role = ROLES["owner" if owner else "peer"]
    route.update(single_goal=True, audit_phase=goal, persistent_role=role)
    if goal == "repair":
        board["priority_evidence"] = board["open_failures"][0]["event"]
    if state.get("test_recovery"):
        board["setup_limit"] = state["test_recovery"]
    if board["current_checks"] and any(
        x["signal"] == "passed_to_passed" for x in board["current_checks"]
    ):
        board["coverage_limit"] = (
            "Passing on both versions gives no evidence that the target behavior changed."
        )
    keep = {
        "you",
        "integrator",
        "assignment",
        "assignment_id",
        "current_tree",
        "coordination",
        "organization_version",
        "work_package",
        "direct",
        "consumer",
        "report_due",
        "assigned_inputs",
        "review_binding",
        "candidate_review",
        "owner_progress",
        "reports_due",
        "handoffs",
        "implementation_peers",
        "version_reviews",
        "public_quotes",
    }
    for k in list(state):
        if k not in keep:
            state.pop(k)
    state["coordination"] = {
        k: v
        for k, v in timing.items()
        if k
        in (
            "remaining_team_tokens",
            "phase",
            "delivery_phase",
            "owner_window",
            "peer_activity",
            "export_state",
        )
    }
    if locked:
        state["coordination"].pop("peer_activity", None)
    state["assigned_inputs"] = {
        f: r for f, r in state.get("assigned_inputs", {}).items() if f in allowed
    }
    if not owner:
        state["version_reviews"] = [
            x for x in state.get("version_reviews", []) if x.get("finding") in allowed
        ]
        route["permitted"] = [f for f in route.get("permitted", []) if f in allowed]
        route["received_patches"] = {
            f: r for f, r in route.get("received_patches", {}).items() if f in allowed
        }
        route["reply_authors"] = {f: x for f, x in route["reply_authors"].items() if f in allowed}
        if review and review["finding"] not in allowed:
            state.pop("candidate_review", None)
    if not owner and state.get("review_binding", {}).get("finding") not in allowed:
        state.pop("review_binding", None)
    if board["open_failures"] and not route.get("final_choice"):
        board.pop("coverage_limit", None)
    state.update(evidence_board=board, primary_goal=goal)
    return role + " Current objective: " + action
