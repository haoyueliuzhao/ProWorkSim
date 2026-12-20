"""One policy edits a live organization graph. The monitor only describes observed facts."""

from collections import Counter
from copy import deepcopy
import json
from .evidence import latest_checks
from . import contracts
from .coordination import IDS, FOCUS, CHECKS, ROLES, normalize, dimensions
from .timing_policy import enum, fields, tool

PROMPT = """You are the only organization strategy agent. Use the public issue and observed project facts as data. Do not solve the issue, prescribe commands, tests, or code. Assess the whole organization: what obligations remain, which findings others can actually use, what distinct result a change could add, and whether there is time to return and use it. A count of actions is not contribution. Prefer independent complementary work over duplicating the same target and version. A new version can supersede a review. Execution errors are not failed behavior. Selected tests do not establish full coverage. Sending, presentation, application and validation are different.
Opening: build a team of one to four. Choose one worker if coordination adds little. Later, KEEP can prioritize a member and select relevant public events without changing responsibilities. ABSTAIN if evidence is missing. CHANGE by patching only affected positions, or replace the entire graph if needed. Never force a change. All graph edits are atomic.
D0 use eligible member IDs. For a patch, omit unchanged members and explicitly pause departures. For rebuild, list all desired active members. Retain holders of unpublished work and pending messages. D1 choose each role. D2 assign work by public quote IDs (empty = whole issue). Quotes are partial anchors, the full issue governs. Include an implementer and cover all anchors. D3 contacts are outgoing active peers, never self. Everyone can reach the integrator. D4 after is one advisory predecessor, not a hard gate. No cycles. D5 check is verification responsibility, not evidence. D6 appoint one active integrator. A new integrator must already hold the current candidate. D7 next is a single head start, not a change in ownership. Use focus_events only for relevant public event IDs. No free text. Call exactly one tool."""


def menu(reqs, eligible, opening, events, flow=False):
    person = fields(
        member=enum(eligible),
        role=enum(ROLES),
        scope=dict(type="array", items=enum(reqs), maxItems=len(reqs)),
        contacts=dict(type="array", items=enum(eligible), maxItems=len(eligible)),
        after=enum(["none", *eligible]),
        check=enum(CHECKS),
    )
    if flow:
        props = person["properties"]
        del props["after"]
        props["deliver_to"] = enum(["none", *eligible])
        props["needs"] = dict(
            type="array",
            maxItems=6,
            items=fields(
                producer=enum(eligible), kind=enum(["patch", "report"]), wait=enum(["hard", "soft"])
            ),
        )
        person["required"] = list(props)
    common = dict(
        focus=enum(FOCUS),
        next=enum(["none", *eligible]),
        focus_events=dict(
            type="array",
            items={"type": "integer", "enum": [*events, 0]},
            maxItems=4,
            description="IDs to emphasize for next member. Empty or 0 for none.",
        ),
    )
    edit = tool(
        "BUILD" if opening else "CHANGE",
        "Full rows for changed or new members. Unchanged patch rows remain. Use empty pause for a rebuild.",
        fields(
            **common,
            mode=enum(["rebuild"] if opening else ["patch", "rebuild"]),
            team=dict(type="array", items=person, maxItems=len(eligible)),
            pause=dict(type="array", items=enum(eligible), maxItems=len(eligible)),
            integrator=enum(eligible),
        ),
    )
    if opening:
        return [edit]
    return [
        tool("KEEP", "Maintain structure, optionally choose next member.", fields(**common)),
        edit,
        tool(
            "ABSTAIN",
            "Retain the graph. Identify what is missing.",
            fields(
                missing=enum(["version", "cost", "product", "validation", "coverage", "recipient"])
            ),
        ),
    ]


def validate(answer, t, events):
    opening = t.plan is None
    if (
        len(answer.get("choices", [])) != 1
        or len(answer["choices"][0].get("message", {}).get("tool_calls") or []) != 1
    ):
        raise ValueError("return exactly one tool call")
    (c,) = answer["choices"]
    (call,) = c["message"]["tool_calls"]
    fn = call["function"]
    name = fn["name"]
    if c["finish_reason"] == "length" or name not in (
        ["BUILD"] if opening else ["KEEP", "CHANGE", "ABSTAIN"]
    ):
        raise ValueError("select a valid tool and complete all fields")
    data = json.loads(fn["arguments"])
    if not isinstance(data, dict):
        raise ValueError("object required")
    if name == "ABSTAIN":
        if set(data) != {"missing"} or data["missing"] not in (
            "version",
            "cost",
            "product",
            "validation",
            "coverage",
            "recipient",
        ):
            raise ValueError("one missing evidence category")
        return dict(action=name, missing=data["missing"], order=[], focus_events=[], dims=[])
    required = {"focus", "next", "focus_events"}
    if name != "KEEP":
        required.update(("mode", "team", "pause", "integrator"))
    if set(data) != required or data["focus"] not in FOCUS:
        raise ValueError(
            f"missing {sorted(required - set(data))}, extra {sorted(set(data) - required)}; focus must be one of {FOCUS}"
        )
    refs = data["focus_events"]
    if (
        not isinstance(refs, list)
        or len(refs) > 4
        or any(type(i) is not int or i not in [0, *events] for i in refs)
    ):
        raise ValueError(f"focus_events: choose up to four IDs from {events}, or []")
    available = set(IDS) - t.closed
    old = {} if opening else {p["member"]: p for p in t.plan["team"]}
    if name == "KEEP":
        plan = deepcopy(t.plan)
    else:
        mode = data["mode"]
        if mode not in ("patch", "rebuild") or (opening and mode != "rebuild"):
            raise ValueError("invalid mode")
        pause = data["pause"]
        if (
            not isinstance(pause, list)
            or not set(pause) <= old.keys()
            or (mode == "rebuild" and pause)
        ):
            raise ValueError("invalid pauses")
        team = {} if mode == "rebuild" else {m: p for m, p in old.items() if m not in pause}
        changed = set()
        if not isinstance(data["team"], list):
            raise ValueError("team must be a list")
        for p in data["team"]:
            m = p["member"]
            if m in changed or m in pause:
                raise ValueError("duplicate or paused member")
            changed.add(m)
            team[m] = p
        for m in old.keys() - team.keys():
            if t.pending(m) or t.unpublished(m):
                raise ValueError("keep pending work and message holders")
        newlead = data["integrator"]
        if (
            not opening
            and newlead != t.plan["integrator"]
            and t.current.get(newlead, t.task["base_tree"]) != t.current[t.plan["integrator"]]
            and not (t.task.get("flow") and t.registry.safe_transfer(t, newlead))
        ):
            raise ValueError("new integrator must have the same candidate first")
        if t.task.get("flow"):
            plan = contracts.compile_graph(
                list(team.values()), newlead, t.task["requirements"], available, data["focus"]
            )
        else:
            plan = normalize(
                dict(
                    choice="CHANGE",
                    team=list(team.values()),
                    integrator=newlead,
                    focus=data["focus"],
                ),
                t.task["requirements"],
                available,
                False,
            )
            plan = plan["plan"]
        if not any(p["role"] == "implement" for p in plan["team"]):
            raise ValueError("missing implementation owner")
        if set(t.task["requirements"]) - {
            r for p in plan["team"] for r in p["scope"] or t.task["requirements"]
        }:
            raise ValueError("unassigned public references")
    members = {p["member"]: p for p in plan["team"]}
    first = data["next"]
    if first != "none" and first not in members:
        raise ValueError("next must be active")
    signature = contracts.contract_dims if t.task.get("flow") else dimensions
    dims = [k for k, v in signature(plan).items() if opening or signature(t.plan)[k] != v]
    if name == "CHANGE" and not dims:
        raise ValueError("no structural change, use KEEP")
    order = []

    def add(m):
        if m in order:
            return
        # Readiness gates producer outputs in the scheduler, not a redundant
        # priority turn for a producer whose artifact is already available.
        if "after" in members[m]:
            add(members[m]["after"])
        order.append(m)

    if first != "none":
        add(first)
    for m, p in members.items():
        if p.get("after") and p["after"] != old.get(m, {}).get("after"):
            add(p["after"])
    return dict(
        action=name,
        mode=data.get("mode"),
        focus=data["focus"],
        plan=plan,
        order=order,
        focus_events=[i for i in refs if i],
        dims=dims + (["D7"] if order or any(refs) else []),
    )


def decide(t, model, facts):
    ids = [e["id"] for e in facts["recent"]]
    errors = []
    for _ in range(2):
        payload = dict(facts, remaining=model.remaining, eligible=sorted(set(IDS) - t.closed))
        if errors:
            payload["correction"] = errors[-1]
        answer = model(
            "OSA",
            dict(
                messages=[
                    dict(role="system", content=contracts.POLICY if t.task.get("flow") else PROMPT),
                    dict(
                        role="user",
                        content=json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
                    ),
                ],
                tools=menu(
                    t.task["requirements"],
                    payload["eligible"],
                    t.plan is None,
                    ids,
                    t.task.get("flow", False),
                ),
                tool_choice="required",
                max_tokens=6144,
            ),
        )
        if answer.get("stop"):
            break
        try:
            result = validate(answer, t, ids)
            t.emit(
                "assessment",
                "OSA",
                request=answer["id"],
                tokens=answer["usage"]["total_tokens"],
                decision=result,
                status="accepted",
            )
            return result
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
            errors.append(str(e)[:140])
            t.emit(
                "assessment",
                "OSA",
                request=answer["id"],
                tokens=answer["usage"]["total_tokens"],
                status="invalid",
                reason=errors[-1],
            )
    return None


def dependencies(t):
    """Measure only published patch obligations. Reachability alone earns no credit."""
    groups = {}
    for fid, x in t.messages.items():
        if not x["patch"]:
            continue
        key = x["author"], x["recipient"], x["tree"]
        groups.setdefault(key, []).append((fid, x))
    rows = []
    for (a, b, tree), items in groups.items():
        ids = [fid for fid, _ in items]
        seen = min((x["seen"] for _, x in items if x["seen"]), default=None)
        sent = items[0][1]["sent"]
        kind = (
            "integrate"
            if t.events[sent - 1].get("integrator", t.plan["integrator"]) == b
            else "review"
        )
        checked = adopted = returned = None
        for e in t.events[seen or len(t.events) :]:
            if e["actor"] != b:
                continue
            k = e["event_type"]
            if e["project_version"] == tree:
                if k == "adopted" and not adopted:
                    adopted = e["event_id"]
                if k == "check_result" and e["status"] in ("passed", "failed") and not checked:
                    checked = e["event_id"]
            if (
                k == "send"
                and e["target"] == a
                and e.get("reply_to") in ids
                and checked
                and e.get("available_event")
                and e["project_version"] == tree
            ):
                returned = e["available_event"]
                break
        auto = next(
            (
                e["event_id"]
                for e in t.events[checked or len(t.events) :]
                if e["event_type"] == "evidence_presented"
                and e["actor"] == a
                and checked in e["sources"]
            ),
            None,
        )
        if t.task.get("flow"):
            applied = [x["applied"] for _, x in items if x.get("applied")]
            adopted = min(applied, default=None)
        resolved = (
            adopted
            if kind == "integrate"
            else min((s for s in [returned, auto] if s), default=None)
        )
        rows.append(
            dict(
                sender=a,
                recipient=b,
                tree=tree,
                kind=kind,
                findings=ids,
                sent=sent,
                seen=seen,
                checked=checked,
                applied=adopted,
                reply=returned,
                automatic=auto,
                resolved=resolved,
                steps=sum(e["event_type"] == "action" for e in t.events[sent:resolved])
                if resolved
                else None,
            )
        )
    return rows


def recent(t):
    kinds = {
        "artifact_checkpoint",
        "attachment_presented",
        "produced",
        "send",
        "presented",
        "check_result",
        "session_end",
        "adopted",
        "reported_reply",
        "finish_window",
        "attempt_not_sent",
        "transition",
        "evidence_presented",
    }
    return [
        dict(
            id=e["event_id"],
            kind=e["event_type"],
            member=e["actor"],
            target=e.get("finding") or e.get("test_target") or e["target"],
            status=e["status"],
            version=(e.get("project_version") or "")[:12],
        )
        for e in t.events
        if e["event_type"] in kinds
    ][-14:]


def contribution(t):
    counts = {m: Counter() for m in t.current}
    unique = set()
    for e in t.events:
        m = e["actor"]
        if m not in counts:
            continue
        c = counts[m]
        k = e["event_type"]
        if k == "check_result" and e["status"] in ("passed", "failed"):
            key = e["project_version"], e.get("test_target") or e.get("invocation"), e["status"]
            c["repeat_check" if key in unique else "first_observed_check"] += 1
            unique.add(key)
        if k == "produced":
            c["versions"] += 1
        if k == "action":
            c["tokens"] += e["tokens"]
    for row in dependencies(t):
        c = counts[row["sender"]]
        c["distinct_published"] += 1
        if row["seen"]:
            c["presented"] += 1
        if row["applied"]:
            c["exactly_applied"] += 1
        if row["resolved"]:
            counts[row["recipient"]]["dependencies_resolved"] += 1
    return counts


def monitor(t, left):
    task = t.task
    info = dict(
        issue=task["issue"],
        anchors=task["requirements"],
        repository=task.get("repo", []),
        capabilities="All workers use the same model and native SDK with isolated checkouts, terminal, editor and public_test. No prior specialization.",
        organization=t.plan,
        recent=recent(t),
        issue_characters=len(task["issue"]),
        remaining=left,
    )
    if t.task.get("flow"):
        info["products_by_role"] = contracts.OUTPUTS
        info["checkpoints"] = t.registry.view(t)
        if t.plan:
            info["contracts"] = {m: contracts.assignment(t, m) for m in t.package}
            info["team_activity"] = t.registry.activity(t)
    if not t.plan:
        return info
    tree = t.current[t.plan["integrator"]]
    info.update(
        candidate=tree,
        versions=t.current,
        contributions=contribution(t),
        dependencies=dependencies(t)[-8:],
        obligations={m: t.work[k] for m, k in t.package.items()},
        closed=sorted(t.closed),
        paused=sorted(t.suspended),
        checks={
            m: [dict(x, applicable=x["tree"] == tree) for x in checks[-3:]]
            for m, checks in t.checks.items()
            if checks
        },
        findings=[
            dict(
                id=f,
                actor=x["author"],
                to=x["recipient"],
                seen=x["seen"],
                tree=x["tree"],
                claim=x["claim"][:240],
                evidence=x["evidence_claim"][:160],
            )
            for f, x in list(t.messages.items())[-6:]
        ],
        activity={
            m: dict(
                steps=len(t.cost[m]),
                unpublished=t.unpublished(m),
                waiting=t.pending(m),
                last_tools=t.events[t.last_action[m] - 1]["tools"] if m in t.last_action else [],
            )
            for m in t.package
        },
    )
    return info


def checkpoint(t, actors, inbox, notices, windows, model, action, folder, gap, focus):
    """Write the entire pre-activation state privately, without mutating any SDK."""
    states = {}
    for m, a in actors.items():
        if m in t.closed:
            continue
        a.send({"save_point": True})
        state = a.read(120)["state"]
        if state["candidate"]["tree"] != t.current[m]:
            raise ValueError("drift at save")
        states[m] = state
    saved = dict(vars(t))
    saved.update(
        products=[[a, x, v] for (a, x), v in t.products.items()],
        closed=sorted(t.closed),
        suspended=sorted(t.suspended),
    )
    data = dict(
        timeline=saved,
        states=states,
        inbox=inbox,
        notices=notices,
        windows=list(windows),
        remaining=model.remaining,
        decision=action,
        gap=gap,
        focus=focus,
    )
    tmp = folder / "boundary.tmp"
    tmp.write_text(json.dumps(data))
    tmp.replace(folder / "boundary.json")


def gap_evidence(t):
    lead = t.plan["integrator"]
    current = t.current[lead]
    gaps = []
    if any(t.pending(m) for m in t.package):
        gaps.append("pending")
    if any(t.unpublished(m) for m in t.package if m != lead):
        gaps.append("unreturned_product")
    if any(
        e["status"] == "failed" for rows in t.checks.values() for e in latest_checks(rows, current)
    ):
        gaps.append("failed_check")
    current_checks = [
        (x.get("target") or x.get("invocation"), x["status"])
        for rows in t.checks.values()
        for x in rows
        if x["tree"] == current and x["status"] in ("passed", "failed")
    ]
    if len(current_checks) > len(set(current_checks)):
        gaps.append("repeat")
    if any(not d["resolved"] and d["tree"] == t.current[d["sender"]] for d in dependencies(t)):
        gaps.append("open_dependency")
    if any(
        x["author"] != lead
        and x["recipient"] == lead
        and x["seen"]
        and x["tree"] != current
        and x["tree"] == t.current[x["author"]]
        and x["author"] in t.package
        for x in t.messages.values()
    ):
        gaps.append("different_version")
    return gaps
