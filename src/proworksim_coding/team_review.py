"""v359. Public progress since the last owner change, independent of B's task ID."""

from collections import Counter

POLICY = """Assess the whole team's progress. A is responsible for editing, integration and delivery.
Baseline passes do not test a fix. If A keeps investigating without editing, consider whether an independent alternative, a small patch or a counterexample would change A's next decision. A also sees the progress facts.
KEEP leaves a finishing or idle B on standby. END parks B, preserving reports. Only REVISE reactivates an idle B. A new candidate or a persistent stall can justify recall.
A new question must add a different observation or product. If the last two attempts added no evidence, change the kind of work or stop. No quotas.
Current published candidate material is attached by the executor. Use verification=candidate for checks of that version. Do not assume a private test exists on a peer tree.
The whole team shares the remaining budget. Workers need room for input, execution and delivery. Do not allocate numeric token caps."""

OWNER = """You own implementation and submission. If investigation has located a plausible defect, try a focused change and check its effect rather than repeating the same baseline probes. A baseline pass or a peer claim is not a repair. Test the actual checkout. No partner approval is needed. If you cannot fix it, be explicit about what remains."""


def progress(events, base, tree):
    start = next(
        (
            e["event_id"]
            for e in reversed(events)
            if e["actor"] == "A" and e["event_type"] == "produced"
        ),
        0,
    )
    actions = tokens = 0
    tests = Counter()
    for e in events[start:]:
        if e["actor"] != "A":
            continue
        if e["event_type"] == "action":
            actions += 1
            tokens += e.get("tokens", 0)
        elif (
            e["event_type"] == "check_result"
            and e["project_version"] == tree
            and e["status"] in ("passed", "failed")
            and e.get("tests")
        ):
            tests[(e.get("invocation") or e.get("test_target") or e["event_id"], e["status"])] += 1
    repeats = sum(n - 1 for n in tests.values())
    # Logarithmic reminders, scoped to a real content change, not a scheduling event.
    level = min(actions // 8, tokens // 240000).bit_length()
    return dict(
        changed=tree != base,
        since_change=start,
        steps=actions,
        tokens=tokens,
        repeated_results=repeats,
        level=level,
    )


def idle(t):
    return bool(getattr(t, "partner_idle", False))


def park(t, reason):
    if idle(t):
        return
    t.partner_idle = True
    t.emit("partner_standby", "B", status="paused", reason=reason)


def owner_view(t, state):
    p = progress(t.events, t.task["base_tree"], t.current["A"])
    state["partner_on_standby"] = idle(t)
    state["owner_progress"] = p
    if not p["changed"]:
        state["candidate_status"] = "No change from baseline. There is no patch to submit."
        if p["level"] or p["repeated_results"]:
            state["next_priority"] = (
                "Move from diagnosis to implementation if justified. Rechecking unchanged code cannot demonstrate a fix."
            )
    else:
        state["candidate_status"] = "Changed checkout. Check issue behavior and regressions."
