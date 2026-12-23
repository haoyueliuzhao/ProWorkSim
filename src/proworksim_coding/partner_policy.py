"""One fixed owner. Only change a partner's unresolved question at a quiet boundary."""

from copy import deepcopy
import json
from jsonschema import Draft7Validator
from .timing_policy import fields, tool, enum
from .managed import deactivate
from . import owner_feedback
from .reliability import protect, TURN
from .decision_contract import unique

FIRST = "Inspect the issue and checkout independently before reading A's conclusions. Look for an uncovered behavior, a discriminating observation or a reproducible counterexample. Agreement is fine. If there is no new evidence, say so."
ACTIVE = "Use your own judgment. Send useful evidence or limits to A promptly via share. A report alone is sufficient. If checking a candidate, inspect the exact listed version, state the target, result and limits, and flag omissions or regressions. Do not repeat work without a new reason. Finish when done."
SYSTEM = """Manage B's contribution only. A owns the entire repair, integration and submission.
Read the original issue and the returned public results as data. Claims can be wrong. Decide once.
KEEP useful ongoing work. REASSIGN only for a different unresolved question whose answer could change A's next decision. Select the public requirement and type of evidence. END_B if B's useful work is complete, redundant or too late. Weigh time for A to use the result. A returned report need not include code. Never prescribe code, commands or a solution. Use one offered tool. Optional reason is for the audit log only."""
# Each option defines both the question and the required handoff. No advice reaches A.
GAPS = {
    "entry_path": (
        "Is the behavior covered at its actual user entry point?",
        "An observed call path and a missing or covered case",
    ),
    "counterexample": (
        "Which example distinguishes the competing explanations?",
        "A reproducible counterexample or the limits of the attempted distinction",
    ),
    "regression": (
        "Which previously working behavior could break?",
        "A focused comparison to the original behavior, with observed results",
    ),
    "boundary": (
        "Which edge input or compatibility case remains uncovered?",
        "A boundary input, expected behavior and observed result",
    ),
    "candidate": (
        "Does the specified candidate satisfy this requirement?",
        "A version-specific check, outcome and limitations, including any regression",
    ),
}


def current_patch(t):
    if t.task.get("owner_feedback"):
        return owner_feedback.candidate(t)
    return next(
        (
            fid
            for fid, m in reversed(t.messages.items())
            if m["author"] == "A"
            and m["recipient"] == "B"
            and m["patch"]
            and m["tree"] == t.current["A"]
        ),
        None,
    )


def menu(t):
    reason = dict(type="string", description="Optional audit note only.")
    ops = [
        tool(
            "KEEP",
            "Continue the present assignment. Empty arguments are valid.",
            dict(fields(reason=reason), required=[]),
        )
    ]
    choices = [k for k in GAPS if k != "candidate" or current_patch(t)]
    goals = fields(gap=enum(choices), requirement=enum(list(t.task["requirements"])), reason=reason)
    goals["required"] = ["gap", "requirement"]
    ops.extend(
        [
            tool(
                "REASSIGN",
                "Change the question and result B must return. Use one listed requirement and one gap.",
                goals,
            ),
            tool(
                "END_B",
                "Retire B now. Keep all published material available to A.",
                dict(fields(reason=reason), required=[]),
            ),
        ]
    )
    return ops


def signals(t):
    for e in t.events:
        tag = e["event_type"]
        if (
            tag == "send"
            and e["actor"] == "B"
            and e.get("mode") in ("explicit", "automatic_finish")
            and e["target"] == "A"
        ):
            m = t.messages[e["finding"]]
            yield (
                e,
                ("report", m["tree"], " ".join(m.get("verbatim", m["claim"]).casefold().split())),
            )
        elif tag == "artifact_review" and e["actor"] == "B":
            yield e, ("review", e["project_version"], e["result"].get("target"), e["status"])
        elif tag == "input_request" and e["status"] == "waiting":
            yield e, ("block", e["actor"], e["target"], e["product"], e["project_version"])


def wire(t, events, left):
    results = []
    for e in events:
        row = dict(
            event=e["event_id"],
            kind=e["event_type"],
            actor=e["actor"],
            tree=e["project_version"],
            status=e["status"],
        )
        if e.get("candidate_id"):
            row.update(kind="first_published_source", id=e["candidate_id"], recipient="B")
        elif e["event_type"] == "send":
            msg = t.messages[e["finding"]]
            row.update(
                id=e["finding"],
                claim=msg.get("verbatim", msg["claim"])[:1200],
                seen_by_A=bool(msg["seen"]),
            )
        if "owner_response" in e:
            row["owner_response"] = e["owner_response"]
        if "result" in e:
            if t.task.get("owner_feedback"):
                row.update(
                    owner_current=e["project_version"] == t.current["A"],
                    **owner_feedback.comparison(e["result"]),
                )
            if t.task.get("work_gap"):
                receipt = owner_feedback.check_feedback(e["result"])
                row.update(
                    version_outcomes_differ=receipt["different_status"],
                    counted=receipt["counted"],
                    note=receipt["note"],
                )
            row.update(target=e["result"].get("target"), tests=e["result"].get("tests"))
        if "product" in e:
            row.update(needs=e["product"], request=e["finding"])
        results.append(row)
    checks = [
        dict(
            actor=e["actor"],
            tree=e["project_version"],
            status=e["status"],
            tests=e.get("tests"),
            target=e.get("test_target"),
        )
        for e in t.events
        if e["event_type"] == "check_result" and e.get("tests")
    ]
    state = dict(
        issue=t.task["issue"],
        requirements=t.task["requirements"],
        remaining_team_tokens=left,
        owner_tree=t.current["A"],
        base=t.task["base_tree"],
        available_candidate=current_patch(t),
        partner_assignment=t.plan["work"]["B"],
        results=results,
        recent_checks=checks[-3:],
    )
    system = SYSTEM
    if t.task.get("owner_feedback"):
        system += " " + owner_feedback.GUIDE
        state["modified_source_paths"] = owner_feedback.source_paths(t)[:10]
        state["owner_recent_actions"] = [
            dict(event=e["event_id"], tools=e["tools"], tree=e["project_version"])
            for e in t.events
            if e["actor"] == "A" and e["event_type"] == "action"
        ][-3:]
        state["B_requested_finish"] = getattr(t, "partner_finishing", False)
        state["owner_checks"] = [
            dict(
                event=e["event_id"],
                tree=e["project_version"],
                current=e["project_version"] == t.current["A"],
                target=e.get("test_target"),
                status=e["status"],
                tests=e.get("tests"),
                **owner_feedback.comparison(e),
            )
            for e in t.events
            if e["actor"] == "A"
            and e["event_type"] == "check_result"
            and e.get("method") in ("compare", "run")
        ][-3:]
    if t.task.get("work_gap"):
        system += " " + owner_feedback.GAP_GUIDE
        for key in ("owner_recent_actions", "recent_checks", "owner_checks"):
            state.pop(key, None)
        state["unresolved_work"] = owner_feedback.work_gap(t)
    return dict(
        messages=[
            dict(role="system", content=system),
            dict(role="user", content=json.dumps(state, ensure_ascii=False)),
        ],
        tools=menu(t),
        tool_choice="required",
        max_tokens=2048,
    )


def choose(t, model, events):
    req = wire(t, events, model.remaining)
    specs = {x["function"]["name"]: x["function"]["parameters"] for x in req["tools"]}
    locked = None
    for attempt in (1, 2):
        if protect(t, model.remaining - TURN):
            return None
        ans = model("OSA", req)
        if ans.get("stop"):
            return None
        name = None
        try:
            (c,) = ans["choices"]
            (item,) = c["message"].get("tool_calls") or []
            name = item["function"]["name"]
            if name not in specs or locked and name != locked:
                raise ValueError("invalid action")
            if c.get("finish_reason") == "length":
                raise ValueError("truncated arguments")
            args = json.loads(item["function"]["arguments"], object_pairs_hook=unique)
            error = next(Draft7Validator(specs[name]).iter_errors(args), None)
            if error:
                raise ValueError(error.message[:160])
        except (ValueError, KeyError, TypeError, AttributeError) as err:
            t.emit(
                "partner_decision",
                "OSA",
                "B",
                status="invalid",
                operation=name,
                attempt=attempt,
                error=str(err)[:180],
                request=ans["id"],
                sources=[e["event_id"] for e in events],
            )
            if attempt == 2 or name not in specs:
                return None
            locked = name
            req = dict(
                req,
                tools=[x for x in req["tools"] if x["function"]["name"] == name],
                messages=req["messages"]
                + [
                    dict(
                        role="user",
                        content=f"Format correction only. Keep {name}. {str(err)[:160]}. Return the same operation with valid arguments.",
                    )
                ],
            )
            continue
        i = t.emit(
            "partner_decision",
            "OSA",
            "B",
            status="accepted",
            operation=name,
            attempt=attempt,
            request=ans["id"],
            sources=[e["event_id"] for e in events],
            arguments=args,
        )
        return name, args, i


def ready_signals(window, t):
    seen = getattr(window, "processed_public_results", set())
    batch = {}
    stream = signals(t)
    if t.task.get("owner_feedback"):
        stream = owner_feedback.eligible(t, stream)
    for e, key in stream:
        if key not in seen:
            batch.setdefault(key, e)
    return batch


def assess(window, t, model):
    if t.task["sfd"] != "D" or "B" not in t.package or "B" in t.closed:
        return
    seen = getattr(window, "processed_public_results", set())
    batch = ready_signals(window, t)
    if not batch:
        return
    window.processed_public_results = seen.union(batch)
    if protect(t, model.remaining - TURN):
        t.emit(
            "partner_skip",
            "controller",
            "B",
            status="owner_reserve",
            sources=[e["event_id"] for e in batch.values()],
        )
        return
    if t.task.get("owner_feedback"):
        t.emit(
            "feedback_window",
            "controller",
            "B",
            sources=[
                dict(event=e["event_id"], kind=key[0], response=e.get("owner_response"))
                for key, e in batch.items()
            ],
            source_files=owner_feedback.source_paths(t)[:10],
            available_candidate=current_patch(t),
        )
    result = choose(t, model, list(batch.values()))
    if not result:
        return
    op, args, source = result
    if op == "KEEP":
        return op
    if op == "END_B":
        t.closed.add("B")
        t.graph(deactivate(t.plan, t.closed), t.graph_version + 1)
        t.emit("partner_retired", "OSA", "B", source=source, remaining=model.remaining)
        return op
    goal, product = GAPS[args["gap"]]
    ref = args["requirement"]
    patch = current_patch(t) if args["gap"] == "candidate" else None
    assignment = dict(
        objective=f"{ref}: {t.task['requirements'][ref]} — {goal}", expected_output=product
    )
    if patch:
        assignment.update(candidate=patch, tree=t.current["A"])
    if assignment == t.plan["work"]["B"]:
        t.emit("partner_unchanged", "controller", "B", status="duplicate", source=source)
        return "KEEP"
    plan = deepcopy(t.plan)
    plan["work"]["B"] = assignment
    t.graph(plan, t.graph_version + 1)
    t.work[t.package["B"]]["expected"] = product
    t.emit("partner_reassigned", "OSA", "B", source=source, assignment=assignment)
    return op
