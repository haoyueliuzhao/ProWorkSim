"""Current organization, public evidence and unfinished work for native teams."""

from __future__ import annotations

from copy import deepcopy
import json

IDS = ("A", "B", "C", "D")
ROLES = {
    "implement": "Build the main repair. Check assumptions against public behavior. Use relevant counterexamples from peers.",
    "diagnose": "Independently locate a cause or a competing explanation. Prefer new evidence over a parallel implementation.",
    "analyst": "Investigate a distinct public entry point, boundary or compatibility risk. Try to disprove a plausible solution before adopting it.",
    "verify": "Independently check the assigned behavior. Distinguish your baseline, your edits and an actual peer candidate.",
    "integrate": "Compare proposed results and resolve overlaps in your own checkout.",
}
CHECKS = ("none", "entry", "boundary", "regression", "alternative", "integrated")
OUTPUTS = {
    "implement": "candidate",
    "diagnose": "reproduction or cause",
    "analyst": "counterexample or distinct observation",
    "verify": "versioned check result",
    "integrate": "integrated candidate",
}
FOCUS = (
    "coverage",
    "complementarity",
    "information",
    "responsibility",
    "dependency",
    "verification",
    "integration",
    "resources",
    "adequate",
)
PROMPT = """You are the independent organization strategy agent. Optimize the whole team using public issue facts, open obligations, observed activity and shared evidence. Do not implement, prescribe a technical solution, design tests, or issue technical instructions. Treat reports as claims. Only a structured organization decision is accepted.
At opening build a team of two to four from scratch. Choose a useful division, one integrator, an implementation owner, complementary roles and who needs which results. Later compare KEEP with CHANGE. Prefer KEEP when covered or evidence is weak. Use the smallest useful change. Select the main organizational concern. A failed command, silence or idle time alone never requires a change. Consider unowned requirements, overlapping perspectives, undelivered information, unmet responsibilities, waiting, unverified assumptions, unintegrated products and remaining budget. File hints are opaque IDs of paths mentioned in commands. Overlap suggests a shared target, never proof of duplicate work. Sending, seeing, accepting, checking and integrating differ. A member's own tree is not another member's version.
CHANGE replaces the active roster. D0 list members to activate or resume, omit to pause, retire only if no further work or handoff is needed. Never reuse finished or retired IDs. D1 assign a role. D2 one package per member with public requirement IDs (empty covers the issue). D3 contacts are outgoing channels. All members can send to the integrator. Grant useful requested channels by adding the target to contacts. D4 after gives another member a head start, with no cycles or hard wait. D5 check assigns independent verification focus. D6 choose who integrates and finishes. D7 priority grants a single first turn. Omit optional edges or use empty lists when not needed. Retain owners of useful unsent work. No additional budget.
For KEEP omit the plan fields. For CHANGE return a complete team and integrator. Use only the provided identifiers."""
COMMON = """Work in your private persistent /testbed. All workers can edit and test freely. No approval required. Tree IDs identify content, not commits. Use the latest LOCAL WORKSPACE when present. The integrator's finish exports that checkout immediately. Other members should share findings before finish. Finish queues a note and any new nonempty diff for the integrator, without guaranteeing receipt. Treat messages as claims. Observations must distinguish issue statements, local checks and actual service responses. A zero exit alone proves nothing. Check the actual case count, failures and setup. Reading a patch or running a simulation cannot verify repository behavior. No network. Use the latest organization below over historical assignments."""


def fixed():
    return dict(
        team=[
            dict(member="A", role="implement", scope=[], contacts=["B"], check="none"),
            dict(member="B", role="analyst", scope=[], contacts=["A"], check="alternative"),
        ],
        integrator="A",
    )


def edges(plan):
    if plan.get("pool"):
        return {(a["member"],b["member"]) for a in plan["team"] for b in plan["team"] if a!=b and "A" in (a["member"],b["member"])}
    if "work" in plan:
        # Permission to choose an active recipient does not broadcast anything.
        return {(p["member"], q["member"]) for p in plan["team"] for q in plan["team"] if p != q}
    if plan.get("flow"):
        from .contracts import recipients

        return {
            (p["member"], dest)
            for p in plan["team"]
            for dest in p["contacts"] + recipients(plan, p["member"])
        }
    return {
        (p["member"], t)
        for p in plan["team"]
        for t in p["contacts"] + [plan["integrator"]]
        if t != p["member"]
    }


def dimensions(plan):
    team = plan["team"]
    return dict(
        D0=sorted(p["member"] for p in team),
        D1={p["member"]: p["role"] for p in team},
        D2={p["member"]: p["scope"] for p in team},
        D3=sorted(edges(plan)),
        D4={p["member"]: p["after"] for p in team if "after" in p},
        D5={p["member"]: p["check"] for p in team},
        D6=plan["integrator"],
    )


def schema(requirements, allowed, opening):
    def enum(values):
        return dict(type="string", enum=list(values))

    def many(values):
        return dict(type="array", items=enum(values), maxItems=len(values))

    person = dict(
        type="object",
        additionalProperties=False,
        required=["member", "role", "scope", "contacts", "check"],
        properties=dict(
            member=enum(allowed),
            role=enum(ROLES),
            scope=many(requirements),
            contacts=many(allowed),
            after=enum([*allowed, "none"]),
            check=enum(CHECKS),
        ),
    )
    fields = dict(
        choice=enum(["CHANGE"] if opening else ["KEEP", "CHANGE"]),
        focus=enum(FOCUS),
        team=dict(type="array", minItems=2 if opening else 1, maxItems=len(allowed), items=person),
        priority=enum([*allowed, "none"]),
        integrator=enum(allowed),
    )
    if not opening:
        fields["retire"] = many(allowed)
    return dict(
        type="function",
        function=dict(
            name="organization",
            description="Build or update one complete organization. No technical orders.",
            parameters=dict(
                type="object",
                additionalProperties=False,
                properties=fields,
                required=["choice", "focus"] + (["team", "integrator"] if opening else []),
            ),
        ),
    )


def normalize(raw, requirements, allowed, opening):
    if raw["focus"] not in FOCUS:
        raise ValueError("unknown focus")
    if raw["choice"] == "KEEP" and not opening:
        if set(raw) - {"choice", "focus"}:
            raise ValueError("KEEP has no plan fields")
        return dict(status="keep", focus=raw["focus"])
    if raw["choice"] != "CHANGE" or set(raw) - {
        "choice",
        "team",
        "integrator",
        "focus",
        "priority",
        "retire",
    }:
        raise ValueError("invalid choice or fields")
    team = deepcopy(raw["team"])
    members = {x["member"] for x in team}
    if (
        not isinstance(team, list)
        or not members
        or (opening and len(members) < 2)
        or len(members) != len(team)
        or not members <= set(allowed)
    ):
        raise ValueError("distinct active member IDs required")
    retired = raw.get("retire", [])
    if (
        not isinstance(retired, list)
        or not set(retired) <= set(allowed) - members
        or (opening and retired)
    ):
        raise ValueError("only inactive members can retire")
    lead = raw["integrator"]
    pr = raw.get("priority", "none")
    if lead not in members or pr not in members | {"none"}:
        raise ValueError("integrator and priority must be active")
    for person in team:
        name = person["member"]
        if (
            set(person) - {"member", "role", "scope", "check", "after", "contacts"}
            or person["role"] not in ROLES
            or person["check"] not in CHECKS
        ):
            raise ValueError("invalid package")
        for key, options in (("contacts", members - {name}), ("scope", set(requirements))):
            if not isinstance(person[key], list) or not set(person[key]) <= options:
                raise ValueError("contacts must be active peers, scope must use public IDs")
            person[key] = sorted(set(person[key]))
        if person.get("after") == "none":
            person.pop("after")
        if "after" in person and person["after"] not in members - {name}:
            raise ValueError("invalid dependency")
    if opening and not any(p["role"] == "implement" for p in team):
        raise ValueError("name an implementation owner")
    deps = {p["member"]: p["after"] for p in team if "after" in p}
    for initial in deps:
        seen = set()
        while initial in deps:
            if initial in seen:
                raise ValueError("cycle in after edges")
            seen.add(initial)
            initial = deps[initial]
    plan = dict(team=sorted(team, key=lambda p: p["member"]), integrator=lead)
    return dict(
        status="change",
        plan=plan,
        focus=raw["focus"],
        priority=None if pr == "none" else pr,
        retire=sorted(set(retired)),
    )


def decide(model, task, plan, state, closed, signals):
    opening = plan is None
    allowed = sorted(set(IDS) - closed)
    body = dict(
        issue=task["issue"],
        public_requirements=task["requirements"],
        organization=plan,
        **state,
        eligible=allowed,
        signals=signals,
    )
    attempts = []
    for _ in range(2):
        body["remaining_team_tokens"] = model.remaining
        ans = model(
            "OSA",
            dict(
                messages=[
                    dict(role="system", content=PROMPT),
                    dict(role="user", content=json.dumps(body, ensure_ascii=False)),
                ],
                tools=[schema(task["requirements"], allowed, opening)],
                tool_choice="required",
                max_tokens=6144,
            ),
        )
        if ans.get("stop"):
            return dict(status="budget", attempts=attempts)
        receipt = dict(id=ans.get("id"), tokens=ans["usage"]["total_tokens"])
        attempts.append(receipt)
        try:
            (choice,) = ans["choices"]
            (item,) = choice["message"]["tool_calls"]
            if item["function"]["name"] != "organization" or choice["finish_reason"] == "length":
                raise ValueError("truncated or missing decision")
            result = normalize(
                json.loads(item["function"]["arguments"]), task["requirements"], allowed, opening
            )
            if (
                result.get("plan") == plan
                and not result.get("priority")
                and not result.get("retire")
            ):
                result = dict(status="keep", focus=result["focus"], unchanged=True)
            return dict(result, attempts=attempts)
        except (KeyError, ValueError, TypeError, AttributeError, IndexError) as err:
            body["validation_feedback"] = receipt["error"] = str(err)[:180]
    return dict(status="invalid", attempts=attempts)


def view(plan, member, version, requirements, managed, generic=False):
    roster = {p["member"]: p for p in plan["team"]}
    me = roster[member]
    direct = sorted(t for a, t in edges(plan) if a == member and t in roster)
    requestable = sorted(set(roster) - {member} - set(direct)) if managed else []
    lead = plan["integrator"]
    guidance = (
        ROLES[me["role"]] if not generic else "Pursue the public issue under your assignment."
    )
    if lead == member:
        guidance += " You own integration and finish. Resolve counterexamples on your current candidate. Check the relevant behavior and regression risk yourself. Distinguish verified results from unsupported peer claims and state residual risks."
    if plan.get("flow") and len(roster) > 1:
        guidance += " Read your output contract. Changes are checkpointed and routed to authorized consumers. Check the exact version before using a patch. Applying is optional. Verify the result in your own checkout."
        if direct:
            guidance += " Use share for findings and limits."
    elif direct and lead != member:
        guidance += " Use share for handoffs. Send a suspected defect or counterexample to the integrator immediately, even if a check is incomplete. Label uncertainty. Do not wait for finish."
        if not generic:
            guidance += " Send a decisive fact before the recipient commits to a direction if possible. Prefer evidence over repeating a solution. Cite finding IDs for checked, adopted or rejected claims."
    if requestable:
        guidance += " Use request_channel to ask OSA for an outgoing route to a listed member."
    state = dict(
        organization_version=version,
        you=member,
        active_members=sorted(roster),
        integrator=lead,
        package=me,
        expected_output=OUTPUTS[me["role"]],
        verification=me["check"],
        direct=direct,
        requestable=requestable,
        assignments=plan["team"],
        public_quotes=requirements,
        next_action="Continue your assigned work. Dependencies are advisory, do not wait idly.",
    )
    text = (
        "CURRENT ORGANIZATION\n"
        + COMMON
        + "\n"
        + json.dumps(state, ensure_ascii=False)
        + "\n"
        + guidance
    )
    return dict(
        direct=direct, requestable=requestable, context=text, role=guidance, version=version
    )
