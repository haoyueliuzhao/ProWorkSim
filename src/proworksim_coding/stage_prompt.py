"""Project existing four-view facts into a short worker brief. Never consume grader data."""

import json
import re
from .experience import digest

STAGES = {
    "implement": "Turn the strongest supported diagnosis into a small reversible source edit now. Check the edit against the original behavior. If blocked, identify a specific missing fact and use a different route to obtain it. Re-reading unchanged material is not implementation.",
    "explore": "Read the original requirement and inspect a public entry point in your checkout before taking peer claims. Identify a behavior that would contradict your interpretation.",
    "distinguish": "Compare two plausible explanations. Find an input, caller or existing contract where their predictions differ. Seek evidence beyond already covered angles. A negative result is useful.",
    "challenge": "Try to falsify this candidate at an uncovered boundary or existing caller. Compare the same input on the original and exact candidate. Report the observed difference, version and limits. Source inspection is not execution.",
    "repair": "Investigate the failing behavior against the original requirement. Preserve unrelated improvements. After changing code, rerun that same input and regression checks on the new tree. A rollback alone is not proof.",
    "integrate": "Reconcile outstanding findings with the actual checkout. Preserve working changes. Check remaining risks on the final version and finish with limitations. No peer sign-off is required.",
}
BLOCKED = "A blocked attempt yields no verdict. Correct the selector or environment if possible, or switch evidence source. Avoid repeating an unchanged failing invocation."


def receipts(t, viewer):
    """A return to the owner is visible only through a real review audience or own action."""
    tree = t.current[viewer]
    failures = {}
    latest = None
    for e in t.events:
        kind = e["event_type"]
        if kind not in ("artifact_review", "check_result"):
            continue
        if e["actor"] != viewer and not (
            kind == "artifact_review" and viewer in e.get("audience", [])
        ):
            continue
        r = e.get("result", e)
        tested = e["project_version"]
        if (
            r.get("tree", tested) != tested
            or (r.get("tests") or 0) <= 0
            or r.get("load_failure")
            or r.get("status") not in {"passed", "failed"}
        ):
            continue
        target = r.get("test_target") or r.get("target")
        row = dict(
            event=e["event_id"],
            tree=tested,
            by=e["actor"],
            target=target,
            status=r["status"],
            cases=r["tests"],
        )
        if tested == tree:
            latest = row
        if not target or not r.get("invocation"):
            if r["status"] == "failed" and tested == tree:
                failures[e["event_id"]] = row
            continue
        key = target, r["invocation"], r.get("probe_blob")
        if r["status"] == "failed":
            failures[tested, key] = row
        elif tested == tree:
            # A pass elsewhere, including another member's baseline, cannot clear this risk.
            for k in list(failures):
                if isinstance(k, tuple) and k[1] == key:
                    failures.pop(k)
    from .closure import relation
    current = []
    for row in failures.values():
        if row["tree"] == tree:
            current.append(row)
        elif t.task.get("pool") and tree != t.task["base_tree"] and relation(t,row["tree"],tree)[0]=="auxiliary_only":
            current.append(row)
    return dict(
        latest_here=latest,
        failed_here=current[-2:],
        earlier_failures=[v for v in failures.values() if v not in current][-2:],
    )


def project(t, m, state, guide, locked, independent):
    owner = m == "A"
    spec = state["assignment"]
    state["assignment_id"] = "AS:" + t.package[m]
    if locked:
        state.pop("access", None)
    else:
        state["check_scope"] = receipts(t, m)
    checks = state.get("check_scope", {})
    closing = state.get("coordination", {}).get("delivery_phase") in (
        "owner_review",
        "last_opportunity",
    )
    candidate = state.get("candidate_review")
    matched = state.get("review_binding", {}).get("status") == "matching_checkout"
    timing = state.get("coordination", {})
    progress = state.get("owner_progress", {})
    export = timing.get("export_state", {})
    priority = state.get("owner_priority")
    empty = t.current[m] == t.task["base_tree"]
    needs_source = empty or (
        bool(export) and not export.get("possible_source") and not checks.get("failed_here")
    )
    peers = state.get("implementation_peers", [])
    received = (
        any(
            x.get("recipient") == "A" and x.get("seen") and x.get("patch") and not x.get("applied")
            for x in t.messages.values()
        )
        if owner
        else False
    )
    # A progress message alone is not localization. Count only actually presented
    # reports with inspection anchors or receipts; they still require verification.
    located = owner and any(
        item.get("recipient") == "A"
        and item.get("seen")
        and not item.get("patch")
        and (
            item.get("provenance", {}).get("same_version_receipts")
            or re.search(
                r"\b[\w./-]+\.(?:py|js|ts|c|cc|cpp|h|go|rs|java|rb)\b", item.get("claim", "")
            )
        )
        for item in t.messages.values()
    )
    implement_now = (
        owner
        and needs_source
        and (
            priority
            or closing
            or progress.get("tokens", 0) >= 350000
            or (progress.get("steps", 0) >= 6 and located)
        )
    )
    if owner and timing.get("delivery_phase") == "last_opportunity":
        phase = "integrate"
    elif owner and received and needs_source:
        phase = "integrate"
    elif (
        owner
        and peers
        and needs_source
        and not priority
        and not closing
        and progress.get("tokens", 0) < 700000
    ):
        phase = "distinguish" if t.last_action.get("A") else "explore"
    elif implement_now:
        phase = "implement"
    elif owner and closing:
        phase = "integrate"
    elif locked or (owner and not t.last_action.get(m)):
        phase = "explore"
    elif not owner and spec.get("product") == "patch":
        phase = "implement" if empty else "repair" if checks.get("failed_here") else "challenge"
    elif owner and not empty and (checks.get("failed_here") or checks.get("earlier_failures")):
        phase = "repair"
    elif (candidate or matched) and not owner:
        phase = "challenge"
    elif owner and t.current[m] != t.task["base_tree"]:
        phase = (
            "integrate"
            if (checks.get("latest_here") or {}).get("status") == "passed"
            else "challenge"
        )
    else:
        phase = "distinguish"
    state["work_phase"] = phase
    if owner and peers and not received and not closing and phase != "implement":
        state["division_of_work"] = (
            "Partner patch in progress: "
            + ",".join(peers)
            + ". Independently prepare a check or work outside that scope. Do not wait indefinitely."
        )
    if owner and peers and not received and phase == "distinguish" and not closing:
        state["next_priority"] = state["division_of_work"]
    elif owner and received:
        state["next_priority"] = (
            "Inspect received patches against your checkout and integrate only useful changes."
        )
    elif priority:
        state["next_priority"] = priority
    elif owner and phase == "implement":
        state["next_priority"] = (
            "No source repair identified. Move from investigation to a reversible implementation if justified."
        )
    if owner and state.get("next_priority"):
        guide += " " + state["next_priority"]
    if state.get("test_recovery"):
        guide += " " + state["test_recovery"]
    # Both arms observe identical receipts. Only D1 replaces the v365 instruction wording.
    if not t.task.get("targeted"):
        return guide
    scope = spec.get("input_case", "issue")
    output = spec.get("expected_output") or spec.get("product", "observation")
    brief = f"{state['assignment_id']} [{scope}] {spec['objective']} Return {output}"
    if not owner:
        brief += (
            " to A when communication opens."
            if locked
            else " to A. Report limits or no_new_evidence. Finish when done."
        )
    if owner and closing and phase == "integrate":
        return (
            brief
            + " Reconcile the current snapshot with open checks and peer reports. Preserve the best verified work."
        )
    lines = [brief, STAGES[phase]]
    if not owner and not locked and spec.get("product") == "patch":
        lines.append(
            "Implement the assigned repair in your checkout. Send the actual patch to A with share(attach_patch=true) and state what you verified."
        )
    if owner and state.get("next_priority"):
        lines.append(state["next_priority"])
    if candidate and spec.get("product") != "patch":
        lines.append(
            f"Check {candidate['finding']} on {candidate['tree']} via public_test compare only if listed in review_targets or use the matching checkout. Flag missing access."
        )
    elif not owner and spec.get("needs_candidate") and not matched:
        lines.append("No current candidate bound. Check the original behavior independently.")
    if phase == "repair":
        failed = (checks["failed_here"] or checks["earlier_failures"])[-1]
        lines.append(
            f"See event {failed['event']} from {failed['tree']}. Recheck on your current tree. Earlier failures are risks, not a verdict on a new version."
        )
    if owner:
        lines.append("You alone integrate and submit with finish. Do not wait for approval.")
    if state.get("report_due"):
        lines.append("Return the current evidence or blocker promptly.")
    last = next(
        (
            e
            for e in reversed(t.events)
            if e["actor"] == m
            and e["event_type"]
            in (
                "action",
                "artifact_review",
                "check_result",
                "repeated_no_progress",
                "execution_incident",
            )
        ),
        {},
    )
    if state.get("test_recovery"):
        lines.append(state["test_recovery"])
    elif last.get("event_type") in ("execution_incident", "repeated_no_progress") or last.get(
        "status"
    ) in {"probe_error", "invalid_target", "no_cases", "runner_error", "timeout", "not_run"}:
        lines.append(BLOCKED)
    return independent + " " + " ".join(lines)


def trace(t, member, wire, kind, state=None):
    """Keep the cursor and the immutable projection key out of provider input."""
    data = state or {}
    owner = member == "A"
    osa = kind == "osa"
    candidate = None
    if osa:
        candidate = data["owner_tree"] if data.get("candidate_id") else None
    elif owner and kind == "worker":
        candidate = t.current[member] if t.current[member] != t.task["base_tree"] else None
    elif kind == "worker":
        review = data.get("review_binding", {})
        if data.get("candidate_review") or review.get("status") == "matching_checkout":
            candidate = review.get("tree")
    return dict(
        run_id=t.task["run_id"],
        agent_id=member,
        prompt_version=("v387-" if t.task.get("core387") else "v386-" if t.task.get("receipts386") else "v385-" if t.task.get("evidence_contract") else "v376-" if t.task.get("restart") else "v374-" if t.task.get("gap_assignment") else "v372-")
        + (
            "osa"
            if osa
            else "summary"
            if kind == "summary"
            else "targeted"
            if t.task.get("graph_focus") or t.task.get("targeted")
            else "common"
        ),
        role="organizer" if osa else "owner" if owner else "investigator",
        assignment_id="AS:" + t.package[member] if member in t.package else None,
        phase=data.get("work_phase", kind),
        graph_snapshot=dict(
            run=t.task["run_id"],
            through=len(t.events),
            organization=t.graph_version,
            projection=digest(data),
        ),
        candidate_snapshot=candidate,
    )


def visible(request):
    """Explicit records only. Exclude guessed IDs from issue prose or generated reasoning."""
    ids = set()
    for msg in request["messages"]:
        if msg["role"] != "user":
            continue
        raw = msg["content"]
        if not isinstance(raw, str):
            raw = "".join(p.get("text", "") for p in (raw or []) if isinstance(p, dict))
        ids.update(re.findall(r"\[Finding (F\d+) from [A-D], source tree ", raw))
    end = request["messages"][-1]["content"]
    if isinstance(end, str) and end.startswith("CURRENT ORGANIZATION\n"):
        data = json.loads(end.split("\n", 3)[2])
    elif isinstance(end, str) and end.startswith('{"issue":') and "team_budget_left" in end:
        data = json.loads(end)
    else:
        return sorted(ids)

    def visit(o):
        if isinstance(o, list):
            for item in o:
                visit(item)
        elif isinstance(o, dict):
            for k, v in o.items():
                if k in {"id", "event", "finding"} and isinstance(v, int):
                    ids.add("E" + str(v))
                if k in {"id", "finding"} and isinstance(v, str) and re.fullmatch("F[0-9]+", v):
                    ids.add(v)
                if k != "issue":
                    visit(v)

    for k in (
        "version_reviews",
        "evidence_board",
        "work_progress",
        "handoffs",
        "version_risks",
        "progress_view",
        "recent_results",
        "open_checks",
        "check_scope",
        "checks",
        "findings",
        "verification_feedback",
        "verification",
        "last_verification",
        "received_sources",
    ):
        visit(data.get(k))
    for key in ("assigned_inputs", "received_sources"):
        ids.update(data.get(key, {}))
    for key in ("recent_test_setup_failures", "candidate_review", "review_binding"):
        visit(data.get(key))
    return sorted(ids)


def provenance(t, author, package, checkout, claim):
    """A receipt on the claimed tree supports attribution only, not the report's interpretation."""
    known = {checkout}
    for fid, x in t.messages.items():
        if x["recipient"] == author and x.get("file_seen"):
            known.add(x["tree"])
    from .closure import receipt

    runs = []
    for e in t.events:
        if (
            e["actor"] != author
            or e["work_package"] != package
            or e["event_type"] not in ("check_result", "artifact_review")
        ):
            continue
        tree = e["project_version"]
        r = e.get("result", e)
        if not tree or r.get("tree", tree) != tree:
            continue
        known.add(tree)
        row = receipt(e, t.task["base_tree"])
        if row and row["input_id"]:
            runs.append(row)
    ref = claim if claim in known else None
    return dict(
        assignment_id="AS:" + package,
        sender_checkout=checkout,
        claimed_snapshot=ref,
        scope="declared" if ref else "unresolved" if claim else "unspecified",
        same_version_receipts=[r for r in runs if r["tree"] == ref][-2:],
        # Report text is untrusted. Preserve the runner's actual tree even if the
        # author meant a different version or never named one.
        observed_checks=runs[-2:],
        coverage="unconfirmed",
    )
