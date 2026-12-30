"""v370 read-only projection from the existing task, organization, receipt and artifact records."""

from .reliability import relevant_files
from .artifacts import classify
from .independence import private

GOALS = {
    "return": "Send A the observation that could change the repair or test. Name the input or source, actual result and limitation. If blocked, state the obstacle. If exhausted, finish with no_new_evidence. No unsupported verdict.",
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
    "peer": "Form your own view from the issue and source. Seek a missing case beyond other assigned directions. Agreement is fine. Return a concrete finding and its limits to A when permitted.",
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
        or r.get("import_issue")
        or r.get("load_failure")
        or r.get("status") not in ("passed", "failed")
    ):
        return None
    target = r.get("test_target") or r.get("target")
    invocation = r.get("invocation")
    ref = r.get("reference") or {}
    from .evidence import comparable_run
    matched = (
        comparable_run(r,ref) and ref.get("tests")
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
        intended_requirement=r.get("intended_requirement"),
        coverage="not_established",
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
        if e["event_type"] in ("assignment_result","work_paused") and e.get("handoff"):
            rows.append(dict(event=e["event_id"], status=e["status"], **e["handoff"]))
    return rows[::-1]


# Reuse the existing interim reporting budget. This is a review cue, never a quota.
REPORT_BUDGET = 160_000


def activity(t, member):
    """Only observed work on this assignment. Never expose shell text or private hypotheses."""
    key = t.package[member]
    events = [e for e in t.events if e["actor"] == member and e.get("work_package") == key]
    spent = 0
    actions = []
    attempts = set()
    results = set()
    changes = set()
    returned = None
    repeats = 0
    last_signal = None
    first_review = None
    last_output = 0
    at_output = 0
    inspected = set()
    blocker = None
    tools = []
    source_present = False
    imported = {
        e["project_version"]
        for e in events
        if e["event_type"] == "tree_match"
        or (e["event_type"] == "artifact_checkpoint" and e["status"] == "applied")
    }
    manifested = {
        e["project_version"]
        for e in events
        if e["event_type"] == "artifact_checkpoint" and e["status"] in ("created", "reverted")
    }
    for e in events:
        kind = e["event_type"]
        n = e["event_id"]
        tree = e.get("project_version")
        outcome = None
        if kind == "execution_incident" or (
            kind in ("check_result", "artifact_review")
            and e["status"]
            in ("probe_error", "invalid_target", "runner_error", "timeout", "no_cases", "not_run")
        ):
            blocker = n
        if kind == "file_view_attempt" and e.get("path"):
            inspected.add(e["path"])
        if kind == "action":
            tools.append(e.get("tools", []))
            actions.append(n)
            spent += e.get("tokens", 0)
            if spent >= REPORT_BUDGET and first_review is None:
                first_review = n
        elif kind == "produced" and member == "A" and tree not in manifested:
            # A bare owner version transition can reset elapsed work but cannot prove a source edit.
            outcome = "transition"
        elif kind == "artifact_checkpoint" and e["status"] in ("reverted", "applied"):
            source_present = False
        elif kind == "artifact_checkpoint" and e["status"] == "created":
            if tree not in imported and any(
                classify(p) == "source"
                for p in relevant_files({"files": dict.fromkeys(e.get("paths", []))})
            ):
                source_present = True
                if tree not in changes:
                    changes.add(tree)
                    outcome = "source_edit"
        elif kind in ("check_result", "artifact_review"):
            row = receipt(e, t.task["base_tree"])
            r = e.get("result", e)
            if row and row["input_id"]:
                identity = (
                    tree,
                    row["target"],
                    row["input_id"],
                    row.get("probe_blob"),
                    row["signal"],
                    row["status"],
                )
                if identity in results:
                    repeats += 1
                else:
                    results.add(identity)
                    outcome = "check"
                    last_signal = dict(
                        event=n, tree=tree, status=row["status"], comparison=row["signal"]
                    )
                    if first_review is None:
                        first_review = n
            elif r.get("invocation"):
                identity = (tree, r["invocation"], e["status"])
                if identity in attempts:
                    repeats += 1
                attempts.add(identity)
        elif kind == "public_test_arguments" and e["status"] == "reused":
            repeats += 1
        elif (
            kind == "send"
            and e.get("target") == "A"
            and e.get("mode") in ("explicit", "automatic_finish")
        ):
            # A report alone is not an independent technical milestone.
            returned = n
        if outcome:
            last_output = n
            at_output = spent
            repeats = 0
    boundary = actions[-3] if len(actions) >= 3 else 0
    state = (
        "blocked"
        if blocker and blocker > last_output
        else "new_result"
        if last_output and last_output >= boundary
        else "investigating"
        if inspected or attempts
        else "no_recent_result"
        if actions
        else "starting"
    )
    answer = dict(
        assignment="AS:" + key,
        steps=len(actions),
        state=state,
        recent_tools=tools[-3:],
        inspected_paths=len(inspected),
        blocker=blocker if state == "blocked" else None,
        tokens=spent,
        source_edits=len(changes),
        own_edit=source_present,
        distinct_checks=len(results),
        observed_probes=len(attempts),
        repeat_inputs=repeats,
        report_event=returned,
        since_output=spent - at_output,
        output_event=last_output,
    )
    if last_signal:
        answer["last_check"] = last_signal
        answer["turn_after_check"] = bool(actions and actions[-1] > last_signal["event"])
    if member != "A" and not returned and first_review is not None:
        # One naturally scheduled opportunity, no extra model call or turn reservation.
        unlocked = next(
            (
                e["event_id"]
                for e in t.events
                if e["actor"] == member and e["event_type"] == "independent_inspection"
            ),
            None,
        )
        if unlocked:
            anchor = max(first_review, unlocked)
            answer["return_now"] = not actions or actions[-1] <= anchor
            # A spent exploration budget and a subsequent working turn without
            # a return are cause to review the gap, not evidence the work is useless.
            if (
                actions
                and actions[-1] > anchor
                and spent >= REPORT_BUDGET
                and not source_present
                and not last_signal
            ):
                answer["review_gap"] = "blocked" if state == "blocked" else "no_observable_product"
    if repeats and answer["since_output"] >= REPORT_BUDGET:
        answer["review_repetition"] = True
    return answer


def repeated_failure(t, event):
    """Age of an unchanged owner failure, not a judgment about the proposed fix."""
    return (
        sum(
            e.get("tokens", 0)
            for e in t.events
            if e["event_id"] > event and e["actor"] == "A" and e["event_type"] == "action"
        )
        >= REPORT_BUDGET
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
    # A peer assigned implementation tests its own draft. A received owner
    # candidate is reference material, not the peer's implementation.
    reviewing = bool(review and review["finding"] in allowed and spec.get("product") != "patch")
    tree = review["tree"] if reviewing else t.current[m]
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
    elif (
        not owner
        and state.get("report_due")
        and "A" in route.get("direct", [])
        and state.get("work_progress", {}).get("return_now")
    ):
        goal = "return"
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
        # A copied tree, prior assignment, test or backup cannot stand in for this repair.
        goal = "challenge" if state.get("work_progress", {}).get("own_edit") else "implement"
    elif not owner and spec.get("focus") in (
        "test_setup",
        "entrypoint",
        "cause",
        "boundary",
        "interpretation",
        "compatibility",
    ):
        goal = "distinguish"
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
    if not owner and not locked:
        if goal == "distinguish":
            action = "Answer the assigned question. Compare against the public entry point or a preserved behavior. A different file or wording alone adds no evidence."
        if goal != "return":
            action = spec.get("objective", "").strip() + " " + action
        else:
            action = "For your assignment (" + spec.get("objective", "") + ") " + action
        if spec.get("product") == "patch":
            action += " Attach your own source change with attach_patch=true when ready. Do not send A's copy back."
        if state.get("work_progress", {}).get("review_repetition"):
            action += " This input has already been tried. Change the observation or report the limit and stop."
    if owner and goal == "repair" and repeated_failure(t, board["open_failures"][0]["event"]):
        board["reassess_expectation"] = True
        action = "Reassess this unresolved failure. Check whether the expectation follows from the issue using a different public entry point or counterexample. If confirmed, make a focused fix and retest. Avoid repeating the same inspection."
    if goal == "challenge" and spec.get("product") == "patch":
        action += " Check your current local implementation, not a different received snapshot."
    if goal == "challenge" and reviewing:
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
        "work_progress",
        "other_active_directions",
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
        state.pop("other_active_directions", None)
        state.pop("work_progress", None)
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
