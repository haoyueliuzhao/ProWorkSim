"""Public receipts, private pre-exchange assessment and a stable review target."""

import json

VERSION = "v356.7"
FIRST = (
    "Start from the original issue and public checkout. Inspect relevant code or behavior yourself. "
    "Form your own expected behavior and tentative explanation. Look for a counterexample or an "
    "uncertainty if relevant. Agreement is fine. Do not invent a disagreement. Peer evidence is queued. "
)
FREEZE = (
    "After inspection, use record_evidence with a listed source, expected behavior, observation and "
    "a short hypothesis (unknown is valid). This saves your private first assessment before peer access. "
    "Do not give a reasoning transcript. Exchange public evidence only after this checkpoint."
)
COMPARE = (
    "Check relevant peer claims against your initial assessment. Separate new evidence, repeats and "
    "conflicts. "
    "Use the actual target version. Neither agreement nor disagreement is required."
)
AIM = "The original issue defines success. New assignments cannot replace the repair with advice or prescribe a fix."
AXES = {
    "behavior": "Establish observable behavior at the public entry point.",
    "counterexample": "Seek a distinguishing case or state what remains unknown.",
    "compatibility": "Check compatibility and boundary behavior.",
    "verification": "Compare the specified candidate with the baseline.",
}


def opening_tool(order):
    from .timing_policy import enum, fields, tool

    entry = fields(member=enum(list(order)), focus=enum(list(AXES)))
    return tool(
        "PLAN_WORK",
        AIM + " First member owns the entire repair and delivery. Add only distinct useful checks. "
        "Select one focus per member. No code, filenames, commands or solution instructions.",
        fields(team=dict(type="array", minItems=1, maxItems=4, items=entry)),
    )


def compile_plan(rows, requirements):
    from .compact import compile_work, PRIMARY

    if len({r["focus"] for r in rows}) != len(rows):
        raise ValueError("Choose distinct checks or fewer members.")
    work = [
        dict(
            member=r["member"],
            objective=(PRIMARY[0] + " " if i == 0 else "") + AXES[r["focus"]],
            expected_output=PRIMARY[1]
            if i == 0
            else "Evidence for the original behavior, target and limitations",
        )
        for i, r in enumerate(rows)
    ]
    return compile_work(work, requirements)


def routes(t, producer, original):
    """Contacts do not imply evidence. These roles require access to the proposed change."""
    lead = t.plan["integrator"]
    reviewers = {
        r["member"] for r in t.plan["team"] if r["role"] == "verify" or r["check"] != "none"
    }
    if t.task.get("pool"):
        if producer != "A":
            return ["A"]
        return [
            m
            for m in t.package
            if m != "A"
            and m not in t.parked
            and not private(t, m)
            and (t.task["pool"] == "F3" or t.plan["work"][m].get("needs_candidate"))
        ]
    if "work" in t.plan:
        reviewers.update(set(t.package) - {lead})
    return sorted((set(original) | reviewers | {lead}) & set(t.package) - {producer})


def first(t, m):
    return next(
        (e for e in t.events if e["event_type"] == "initial_assessment" and e["actor"] == m), None
    )


def private(t, m):
    if t.task.get("sfd"):
        return (m != "A" if t.task.get("pool") else m == "B") and not any(
            e["event_type"] == "independent_inspection" and e["actor"] == m for e in t.events
        )
    return t.task.get("evidence_arm") in ("B1", "B2") and not first(t, m)


def sources(t, m):
    return [
        dict(event=e["event_id"], tree=e["project_version"], tools=e["tools"])
        for e in t.events
        if e["actor"] == m
        and e["event_type"] == "action"
        and set(e["tools"]) & {"file_editor", "terminal", "public_test"}
        and e.get("requests")
    ][-6:]


def visible_reviews(t, m):
    # Avoid stale claims. A review of another tree stays in the trace, never certifies this tree.
    return [
        dict(
            id=e["event_id"],
            finding=e["target"],
            reviewer=e["actor"],
            current=e["project_version"] == t.current[m],
            tree=e["project_version"],
            result=e["result"],
        )
        for e in t.events
        if e["event_type"] == "artifact_review" and e["actor"] != m and m in e["audience"]
    ][-4:]


def project(t, m, route, state, guide):
    arm = t.task["evidence_arm"]
    locked = private(t, m)
    note = first(t, m)
    if locked:
        # Use a positive allowlist even on owner closeout and after a partner retires.
        for k in list(state):
            if k not in {
                "you",
                "integrator",
                "current_tree",
                "assignment",
                "public_quotes",
                "organization_version",
                "coordination",
                "consumer",
                "work_package",
            }:
                del state[k]
        route.update(direct=[], reply_ids=[], reply_authors={}, received_patches={}, permitted=[])
        state.update(direct=[], requestable=[])
        guide = FIRST + (
            FREEZE
            if arm == "B2"
            else "After inspection mark readiness with record_evidence and a listed source. You need not submit a hypothesis."
        )
    elif arm == "B2" and note:
        state["my_initial_assessment"] = dict(note["assessment"], source_tree=note["source_tree"])
        own = {
            (r["tree"], r.get("target") or r.get("invocation"))
            for r in t.checks[m]
            if r.get("tests")
        }
        overlap = [
            r
            for rows in state["coordination"].get("automatic_peer_checks", {}).values()
            for r in rows
            if r.get("tests") and (r.get("tree"), r.get("target") or r.get("invocation")) in own
        ]
        if overlap:
            state["overlap_warning"] = (
                "Same version and check target already observed. Seek a distinguishing behavior or explain why rerunning matters."
            )
        guide += " " + COMPARE
    if not locked:
        state["version_reviews"] = visible_reviews(t, m)
        if state["version_reviews"]:
            guide += " Check current versus stale review results before using them."
    refs = sources(t, m)
    state["own_recent_sources"] = refs
    if locked and not refs:
        guide = (
            FIRST
            + "Inspect code, run a command or test first to unlock your private evidence checkpoint."
        )
    if locked and refs:
        guide += (
            " You can now record your assessment. Without it, continue solo; do not wait for mail."
        )
    if not locked and arm == "B2" and state["version_reviews"]:
        state["comparison"] = "Stale results do not verify the current candidate."
    route["pending_ids"] = []
    if not locked and arm in ("B1", "B2", "owner") and not t.task.get("passive_evidence"):
        # A repeat on the same checkout is idempotent. A changed checkout can
        # justify revisiting a previously deferred item.
        news = [
            f
            for f, x in t.messages.items()
            if x["recipient"] == m and (x.get("seen") or x.get("file_seen"))
        ]
        news.extend("R" + str(r["id"]) for r in state["version_reviews"])
        done = {
            e["target"]
            for e in t.events
            if e["actor"] == m
            and e["event_type"] == "assessment_note"
            and e["project_version"] == t.current[m]
        }
        pending = [f for f in news if f not in done]
        route["pending_ids"] = pending
        route["resolved_ids"] = list(sorted(done))
        route["failed_items"] = [
            e["targets"]
            for e in t.events
            if e["actor"] == m
            and e["event_type"] == "evidence_rejected"
            and e["project_version"] == t.current[m]
        ]
    if t.task.get("sfd"):
        from .partner_policy import FIRST as solo_start, ACTIVE

        if m == "B":
            guide = solo_start if locked else ACTIVE
            if locked:
                state["access"] = guide
            elif "candidate" in state["assignment"]:
                target = state["assignment"]
                guide += " Check the assigned candidate via public_test compare with its exact finding ID when available. Distinguish this from your local checkout."
                if target["tree"] != t.current["A"]:
                    guide += " The assigned version is now stale. Identify any newer snapshot before reporting."
        state.pop("own_recent_sources", None)
        route.update(
            evidence_arm=arm,
            independent_gate=locked,
            source_ids=[],
            considered_ids=[],
            review_ids=[],
        )
        return guide
    state["original_goal"] = AIM
    route.update(
        evidence_arm=arm,
        independent_gate=locked,
        source_ids=[r["event"] for r in refs],
        considered_ids=[]
        if locked
        else [
            f
            for f, x in t.messages.items()
            if x["recipient"] == m and (x.get("seen") or x.get("file_seen"))
        ],
        review_ids=[r["id"] for r in state.get("version_reviews", [])],
    )
    if locked:
        # Visible even if the final opportunity reminder replaces the normal guide.
        state["access"] = guide
    return guide


def observed_content(result):
    """Observable inspection, never proof that an agent reasoned independently."""
    import re
    check=result.get("check") or {}
    if check.get("tests") and check.get("status") in ("passed","failed") and not check.get("load_failure"):
        return "counted_test"
    observations=result.get("initial_observation") or []
    requests=result.get("inspection_inputs") or []
    if len(observations)!=len(requests):
        return None
    for (tool,cmd),obs in zip(requests,observations):
        if obs.get("tool")!=tool or obs.get("terminal_busy") or obs.get("error"):
            continue
        text=(obs.get("output") or "").strip()
        if not text or not isinstance(cmd,str):
            continue
        if tool=="file_editor" and cmd=="view" and result.get("view_attempt") and re.search(r"(?m)^\s*\d+\s+\S",text):
            return "source_view"
        if (tool=="terminal" and obs.get("exit_code")==0
            and re.search(r"(?:^|[;&|]\s*|\n)(?:cat|sed|awk|head|tail|grep|rg|git (?:show|grep|diff)|python[.0-9]*|pytest)\s",cmd.strip())
            and not re.search(r"(?<!\S)(?:--files|-l|--files-with-matches)(?:\s|$)",cmd)):
            return "source_or_probe"
    return None


def observe(t, m, result):
    arm = t.task["evidence_arm"]
    if t.task.get("sfd") and private(t, m):
        inspected = (
            result.get("view_attempt")
            or result.get("check", {})
            and result["check"].get("tests")
            or any(
                r.get("tool") == "terminal"
                and r.get("exit_code") == 0
                and r.get("output", "").strip()
                for r in result.get("initial_observation", [])
            )
        )
        if t.task.get("gap_assignment"):
            inspected=observed_content(result)
        if inspected:
            t.emit("independent_inspection", m, source=t.last_action[m], status="observed",
                   **({"basis":inspected} if isinstance(inspected,str) else {}))
    for fid, tree in result.get("imported", {}).items():
        msg = t.messages[fid]
        if msg["recipient"] != m or (tree and tree != msg["tree"]):
            raise ValueError("wrong import")
        t.emit(
            "review_import",
            m,
            fid,
            tree=tree or msg["tree"],
            source=msg["sent"],
            status="verified_tree" if tree else "unavailable",
        )
    for error in result.get("evidence_errors", []):
        targets = result.get("offered_ids", [])
        if error.get("target") in targets:
            targets = [error["target"]]
        t.emit("evidence_rejected", m, status="rejected", error=error, targets=targets)
    for entry in result.get("evidence_notes", []):
        if entry["stage"] == "first":
            event = entry["source"]
            origin = t.events[event - 1]
            if (
                origin["actor"] != m
                or origin["event_type"] != "action"
                or event >= t.last_action[m]
            ):
                raise ValueError("invalid private observation reference")
            if arm not in ("B1", "B2") or first(t, m):
                raise ValueError("duplicate first assessment")
            t.emit(
                "initial_assessment",
                m,
                source=event,
                status="frozen" if arm == "B2" else "ready",
                assessment=entry,
                source_tree=origin["project_version"],
                action=t.last_action[m],
            )
        else:
            fid = entry["finding"]
            if fid.startswith("F"):
                msg = t.messages[fid]
                if msg["recipient"] != m or not (msg["seen"] or msg["file_seen"]):
                    raise ValueError("unseen finding")
                event = msg["sent"]
            else:
                event = int(fid[1:])
                if not any(
                    e["event_type"] == "review_presented"
                    and e["source_event"] == event
                    and e["actor"] == m
                    for e in t.events
                ):
                    raise ValueError("unseen review")
            origin = t.events[event - 1]
            if any(
                e["event_type"] == "assessment_note"
                and e["actor"] == m
                and e["target"] == fid
                and e["project_version"] == t.current[m]
                for e in t.events
            ):
                continue
            t.emit(
                "assessment_note",
                m,
                entry["finding"],
                source=event,
                status=entry["decision"],
                assessment=entry,
                source_tree=origin["project_version"],
                action=t.last_action[m],
            )
    for row in result.get("artifact_reviews", []):
        fid = row["finding"]
        msg = t.messages[fid]
        if msg["recipient"] != m or msg["tree"] != row["tree"] or not msg["file_seen"]:
            raise ValueError("foreign or unpresented review")
        t.emit(
            "artifact_review",
            m,
            fid,
            tree=row["tree"],
            source=msg["file_seen"],
            result=row,
            requirement_scope=list(
                t.work[t.package[m]].get("definition", {}).get("requirement_refs")
                or t.work[t.package[m]]["requirements"]
            ),
            status=row["status"],
            audience=sorted({msg["author"], t.plan["integrator"]}),
        )


def receipt_id(task, member, event):
    return f"{task['run_id']}/{member}/{event}"


def journal(folder, t):
    """Persist newly completed events once, separately from the mutable SDK projection."""
    n = getattr(t, "archived", 0)
    if n == len(t.events):
        return
    with (folder / "events.jsonl").open("a" if n else "x") as out:
        for e in t.events[n:]:
            fields = dict(
                e,
                run_id=t.task["run_id"],
                idempotency_key=receipt_id(t.task, e["actor"], e["event_id"]),
                parent=e.get("source_event"),
                protocol=t.task.get("pool_protocol", "v365")
                if t.task.get("pool")
                else "v358"
                if t.task.get("structured")
                else "v357"
                if t.task.get("four_views")
                else "v356.12"
                if t.task.get("work_gap")
                else "v356.10"
                if t.task.get("owner_feedback")
                else "v356.9"
                if t.task.get("sfd")
                else VERSION,
            )
            out.write(json.dumps(fields, ensure_ascii=False, separators=(",", ":")) + "\n")
    t.archived = len(t.events)


def frontier(t):
    # No graph versions, command counts, resend IDs or repeated self-observations.
    deliveries = frozenset(
        (x["author"], x["recipient"], x["tree"], x.get("claim") if x.get("report") else None)
        for x in t.messages.values()
        if x.get("seen") or x.get("file_seen")
    )
    reviews = frozenset(
        (e["actor"], e["project_version"], e["result"]["target"], e["status"])
        for e in t.events
        if e["event_type"] == "artifact_review"
    )
    return deliveries, reviews


def before_exchange(t, actors, inbox, folder, remaining):
    """Optional prospective owner-only snapshot; never reconstruct a counterfactual from a grade."""
    if t.task.get("evidence_arm") != "B2" or not t.task.get("save_exchange"):
        return
    m = t.plan["integrator"]
    packets = inbox.get(m, [])
    path = folder / "before_exchange.json"
    if not packets or private(t, m) or path.exists() or remaining <= 0:
        return
    if any(
        e["event_type"] == "context_presented" and e["actor"] == m and e["status"] != "independent"
        for e in t.events
    ):
        return
    if any(
        x["recipient"] == m and (x.get("seen") or x.get("file_seen")) for x in t.messages.values()
    ):
        return
    if any(e["event_type"] == "artifact_review" and m in e["audience"] for e in t.events):
        return
    # Only an explicit message, no post-hoc invention of a natural-language rationale.
    bundle = None
    for msg in packets:
        author = msg["author"]
        if msg.get("mode", "explicit") != "explicit" or not first(t, author):
            continue
        attachment = next(
            (
                x
                for x in packets
                if x["author"] == author and x["tree"] == msg["tree"] and x.get("patch")
            ),
            None,
        )
        if not attachment:
            continue
        fields = dict(
            report=msg["message"],
            source=author,
            version=msg["tree"],
            details=msg.get("details", {}),
        )
        bundle = dict(fields=fields, artifact=attachment)
        break
    if not bundle:
        return
    actors[m].send({"save_point": True})
    state = actors[m].read(120)["state"]
    if state["candidate"]["tree"] != t.current[m] or state["attachments"]:
        t.emit("exchange_skipped", m, status="not_clean")
        return
    doc = dict(
        run=t.task["run_id"],
        owner=m,
        remaining=remaining,
        owner_state=state,
        packet=bundle,
        pre_event=len(t.events),
        initial=first(t, m),
    )
    with path.open("x") as f:
        json.dump(doc, f)
    t.emit("exchange_boundary", m, status="saved", remaining=remaining)


def intervention(point, condition):
    """C1 and C2 expose the same assertions. Only C2 carries the inspectable tree."""
    fields = point["packet"]["fields"]
    if condition == "C0":
        return "", None
    if condition == "C1":
        return (
            f"Peer {fields['source']} on version {fields['version']} reported: "
            + fields["report"]
            + " Supporting details: "
            + json.dumps(fields["details"], ensure_ascii=False),
            None,
        )
    if condition == "C2":
        return json.dumps(fields, ensure_ascii=False), point["packet"]["artifact"]
    raise ValueError("unknown condition")
