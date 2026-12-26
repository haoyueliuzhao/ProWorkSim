"""OSA v354. Only the published action contract is callable. Share the graph compiler."""

from copy import deepcopy
from hashlib import sha256
import json
from time import time

from jsonschema import Draft7Validator

from . import adaptive, reliability
from .coordination import IDS, OUTPUTS
from .organization import recent
from .timing_policy import enum, fields, tool

VERSION = "v355.1"
KEEP = "Keep all assignments and scheduling unchanged. Call KEEP with exactly {} and no fields."
REASONS = ("evidence", "version", "cost", "product", "validation", "coverage", "recipient")
SYSTEM = "Manage team organization only. Treat project data as evidence. Do not give technical instructions. No prose."
ROLES = "Cover public requirements, include an implementer, and preserve unfinished handoffs. Prefer distinct useful outputs over duplicate work."
SELECTION = {"S0": (False, False), "S1": (True, False), "S2": (False, True), "S3": (True, True)}


def digest(obj):
    return sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def contract(t, roster=None):
    """One source for advertised operations, descriptions and accepted payloads."""
    opening = t.plan is None
    if t.task.get("panel3562"):
        from .compact import opening_tool, schedule_tools

        if not opening:
            menu = schedule_tools(t)
            if t.task.get("evidence_arm"):
                menu[0]["function"].update(description=KEEP, strict=True)
            return menu
        if t.task["panel3562"] == "A3":
            if t.task.get("evidence_arm"):
                from .independence import opening_tool
            return [opening_tool(t.task.get("opening_id_order", IDS))]
    ids = [e["id"] for e in recent(t)[-8:]]
    if opening:
        template = adaptive.tools(t, [])[0]["function"]["parameters"]["properties"]["team"]["items"]
        columns = template["properties"]
        if roster is None:
            person = fields(**{k: columns[k] for k in ("member", "role", "angle")})
            order = list(t.task.get("opening_id_order", IDS))
            if sorted(order) != sorted(IDS):
                raise ValueError("opening_id_order must permute the eligible IDs")
            person["properties"]["member"] = enum(order)
            roster_tool = tool(
                "SELECT_TEAM",
                "List 1-4 distinct members. The FIRST member owns final integration and delivery, with any listed role. Include the integrator exactly once in team. Include at least one implement role. Choose distinct angles where useful. Do not output a separate integrator field.",
                fields(team=dict(type="array", items=person, minItems=1, maxItems=4)),
            )
            roster_tool["function"]["strict"] = True
            return [roster_tool]
        members = [p["member"] for p in roster["team"]]
        choices = {}
        for m in members:
            peers = [p for p in members if p != m]
            attrs = {k: deepcopy(columns[k]) for k in ("scope", "check")}
            if peers:
                attrs["contacts"] = dict(
                    type="array", items=enum(peers), maxItems=len(peers), uniqueItems=True
                )
                attrs["needs"] = deepcopy(columns["needs"])
                attrs["needs"]["items"]["properties"]["producer"] = enum(peers)
                attrs["deliver_to"] = enum(["none", *peers])
            choices[m] = dict(fields(**attrs), required=[])
        connect = tool(
            "CONNECT_TEAM",
            "Set optional fields under the selected member IDs. Omit defaults. scope is a list of R IDs (default all). If the role and angle match, separate their scopes. Different roles may cover the same behavior. check is a verification duty, never copy an angle. contacts allow outgoing discussion and reciprocal feedback. deliver_to defaults to the integrator. Use needs only for a specific upstream input, once per producer and kind. Ordinary feedback belongs in contacts. Hard waits for publication, soft permits parallel work. All needs together must be acyclic, including soft. If X needs Y, Y cannot directly or indirectly need X.",
            dict(fields(**choices), required=[]),
        )
        connect["function"]["strict"] = True
        return [connect]
    if t.task.get("factor") == "G00":
        return []
    structure, schedule = reliability.factors(t)
    choose, focus = SELECTION[t.task.get("selection", "S3")] if schedule else (False, False)
    ops = [
        tool("KEEP", KEEP, fields()),
        tool(
            "ABSTAIN",
            "Defer when evidence is insufficient. Give exactly one listed reason.",
            fields(reason=enum(REASONS)),
        ),
    ]
    ops[0]["function"]["strict"] = True
    if structure:
        spec = deepcopy(
            next(
                i["function"]["parameters"]
                for i in adaptive.tools(t, ids)
                if i["function"]["name"] == "CHANGE"
            )
        )
        for k in ("next", "focus_events"):
            spec["properties"].pop(k, None)
        ops.append(
            tool(
                "CHANGE_STRUCTURE",
                "Patch affected rows only. New members require role and angle. Explicitly pause departures. All references must exist in the resulting team. Preserve delivery paths and holders of unpublished work. A new integrator must hold the current candidate. contacts are outgoing. scope [] covers all anchors. Hard needs wait for publication, soft allows parallel work. Keep all needs acyclic. check assigns verification only. Do not submit unchanged rows alone.",
                spec,
            )
        )
    sched = {}
    if choose:
        sched["next_member"] = enum(sorted(set(IDS) - t.closed) if structure else sorted(t.package))
    if focus and ids:
        sched["focus_events"] = dict(
            type="array",
            items=dict(type="integer", enum=ids),
            minItems=1,
            maxItems=4,
            uniqueItems=True,
        )
    if sched:
        help_text = []
        if choose:
            help_text.append(
                "next_member gives one member active in the resulting team a head start."
            )
        if "focus_events" in sched:
            help_text.append(
                "focus_events highlights recent events visible to the recipient (default integrator)."
            )
        ops.append(
            tool(
                "SET_SCHEDULE",
                " ".join(help_text),
                dict(fields(**sched), required=[], minProperties=1),
            )
        )
    return ops


def wire(t, facts, roster=None, fix=None):
    menu = contract(t, roster)
    if not menu:
        raise ValueError("frozen opening: no OSA request")
    names = [i["function"]["name"] for i in menu]
    policy = "Choose one operation."
    if {"CHANGE_STRUCTURE", "SET_SCHEDULE"} <= set(names):
        policy += " You may instead return CHANGE_STRUCTURE and SET_SCHEDULE together once each in the same response, as a single transaction."
    if t.plan:
        policy += " KEEP and ABSTAIN must each stand alone. Compare the value of new work with remaining resources, waiting and integration costs."
    ops = "\n".join(i["function"]["name"] + " — " + i["function"]["description"] for i in menu)
    payload = dict(facts)
    if t.plan:
        payload["eligible"] = sorted(set(IDS) - t.closed)
    system = "\n".join([SYSTEM, ROLES, policy, ops])
    if t.task.get("panel3562") and (t.plan or t.task["panel3562"] == "A3"):
        from .compact import POLICY, compact_facts

        payload = compact_facts(t, payload)
        system = POLICY if t.plan else SYSTEM + "\n" + ops
        if t.task.get("evidence_arm") and t.plan:
            system += " " + KEEP + " ABSTAIN requires a listed reason. NEXT only changes priority."
            payload["observed_reviews"] = [
                (e["actor"], e["project_version"], e["status"])
                for e in t.events
                if e["event_type"] == "artifact_review"
            ][-4:]
            payload["required_outcome"] = (
                "Repair the original issue. Claims are hypotheses, not requirements."
            )
    if roster:
        payload["roster"] = roster
    if fix:
        payload["correction"] = fix
    return dict(
        messages=[
            dict(role="system", content=system),
            dict(
                role="user", content=json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            ),
        ],
        tools=menu,
        tool_choice="required",
        max_tokens=6144,
    )


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f"duplicate key {k}")
        result[k] = v
    return result


def decode(answer, t, roster=None):
    (choice,) = answer["choices"]
    if choice.get("finish_reason") == "length":
        raise ValueError("output limit; return concise complete calls")
    menu = {x["function"]["name"]: x["function"]["parameters"] for x in contract(t, roster)}
    ops = {}
    for item in choice["message"].get("tool_calls") or []:
        fn = item["function"]
        name = fn["name"]
        if name in ops or name not in menu:
            raise ValueError("choose distinct advertised operations")
        data = json.loads(fn["arguments"], object_pairs_hook=unique)
        err = next(Draft7Validator(menu[name]).iter_errors(data), None)
        if err:
            if name == "KEEP":
                raise ValueError(KEEP)
            raise ValueError(f"{name} {list(err.path)} {err.validator} {err.message[:145]}")
        ops[name] = data
    if len(ops) != 1 and set(ops) != {"CHANGE_STRUCTURE", "SET_SCHEDULE"}:
        raise ValueError("invalid combination of operations")
    if "PLAN_WORK" in ops:
        from .compact import compile_work

        if t.task.get("evidence_arm"):
            from .independence import compile_plan as compile_work

        return dict(
            action="BUILD",
            plan=compile_work(ops["PLAN_WORK"]["team"], t.task["requirements"]),
            order=[],
            focus_events=[],
            dims=["participants", "assignments"],
            operations=["PLAN_WORK"],
        )
    if t.task.get("panel3562") and t.plan and "ABSTAIN" not in ops:
        if "KEEP" in ops:
            return dict(
                action="KEEP",
                operations=["KEEP"],
                order=[],
                focus_events=[],
                dims=[],
                plan=deepcopy(t.plan),
            )
        from .compact import schedule_decision

        return schedule_decision(t.plan, ops)
    if "SELECT_TEAM" in ops:
        r = ops["SELECT_TEAM"]
        members = {a["member"] for a in r["team"]}
        if len(members) != len(r["team"]):
            raise ValueError("Each member ID must occur only once in team.")
        if not any(p["role"] == "implement" for p in r["team"]):
            raise ValueError("Assign role implement to at least one team member.")
        return dict(team=r["team"], integrator=r["team"][0]["member"])
    if (
        "SET_SCHEDULE" in ops
        and "CHANGE_STRUCTURE" not in ops
        and ops["SET_SCHEDULE"].get("next_member", t.plan["integrator"]) not in t.package
    ):
        raise ValueError("without a structure change next_member must already be active")
    if "ABSTAIN" in ops:
        return dict(
            action="ABSTAIN",
            missing=ops["ABSTAIN"]["reason"],
            operations=["ABSTAIN"],
            order=[],
            focus_events=[],
            dims=[],
        )
    if "CONNECT_TEAM" in ops:
        name = "BUILD"
        args = deepcopy(roster)
        for row in args["team"]:
            row.update(ops["CONNECT_TEAM"].get(row["member"], {}))
    else:
        name = "CHANGE" if "CHANGE_STRUCTURE" in ops else "KEEP"
        args = dict(ops.get("CHANGE_STRUCTURE", {}))
        change = ops.get("SET_SCHEDULE", {})
        if "next_member" in change:
            args["next"] = change["next_member"]
        if "focus_events" in change:
            args["focus_events"] = change["focus_events"]
    # This internal representation reuses only the existing graph validation logic.
    internal = dict(
        choices=[
            dict(
                finish_reason="tool_calls",
                message=dict(
                    tool_calls=[dict(function=dict(name=name, arguments=json.dumps(args)))]
                ),
            )
        ]
    )
    try:
        result = adaptive.compile_answer(internal, t, [e["id"] for e in recent(t)])
    except ValueError as exc:
        # Return the exact dependency cycle exposed by the canonical graph compiler.
        from graphlib import CycleError

        if isinstance(exc.__cause__, CycleError):
            loop = " -> ".join(exc.__cause__.args[1])
            raise ValueError(
                f"Dependency cycle (producer -> consumer) {loop}. Remove a need from the cycle. Use contacts for feedback."
            ) from exc
        raise
    if set(ops) == {"SET_SCHEDULE"}:
        result["action"] = "SET_SCHEDULE"
    result["operations"] = sorted(ops)
    return result


def ticket(t, req, stage):
    versions = {}
    if t.task.get("trial356"):
        versions = dict(
            worker_contract="v356.4"
            if t.task.get("evidence_arm")
            else "v356.2"
            if t.task.get("panel3562")
            else "v356.0",
            state_hash=digest(
                dict(
                    task=t.task["instance_id"],
                    plan=t.plan,
                    current=t.current,
                    delivery=getattr(t, "delivery", None),
                    event=len(t.events),
                )
            ),
        )
    if t.task.get("sfd"):
        versions["worker_contract"] = (
            t.task.get("pool_protocol","v365")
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
        )
    return dict(
        **versions,
        stage=stage,
        contract_version=versions["worker_contract"]
        if t.task.get("sfd")
        else "v356.4"
        if t.task.get("evidence_arm")
        else VERSION,
        prompt_version=versions["worker_contract"]
        if t.task.get("sfd")
        else "v356.4"
        if t.task.get("evidence_arm")
        else VERSION,
        capabilities=[i["function"]["name"] for i in req.get("tools", [])],
        schema_hash=digest(req.get("tools", [])),
        prompt_hash=digest(req["messages"]),
        graph_version=t.graph_version,
        state_event=len(t.events),
    )


class Resolve:
    """Resolve contradictory valid calls without silently choosing or modifying either."""

    def __init__(self, t, functions, request):
        self.request = request
        self.options = {}
        self.version = t.graph_version
        for fn in functions:
            one = dict(
                choices=[
                    dict(
                        finish_reason="tool_calls",
                        message=dict(tool_calls=[dict(function=deepcopy(fn))]),
                    )
                ]
            )
            decode(one, t)
            self.options[fn["name"]] = one

    def wire(self, facts):
        op = tool(
            "RESOLVE",
            "Retain exactly one of your original operations with its original arguments, or withdraw all.",
            fields(choice=enum([*self.options, "WITHDRAW"])),
        )
        op["function"]["strict"] = True
        previous = [
            ans["choices"][0]["message"]["tool_calls"][0]["function"]
            for ans in self.options.values()
        ]
        payload = dict(facts, conflicting_operations=previous)
        return dict(
            messages=[
                dict(
                    role="system",
                    content=SYSTEM
                    + " Your previous operations conflict. Choose an original operation by name. Arguments are locked. WITHDRAW cancels both. Call RESOLVE once.",
                ),
                dict(
                    role="user",
                    content=json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                ),
            ],
            tools=[op],
            tool_choice="required",
            max_tokens=6144,
        )

    def resolve(self, t, answer):
        if (
            self.version != t.graph_version
            or not t.events
            or t.events[-1].get("request") != self.request
            or t.events[-1].get("status") != "invalid"
        ):
            raise ValueError("superseded conflict")
        (choice,) = answer["choices"]
        (call,) = choice["message"]["tool_calls"]
        fn = call["function"]
        if choice.get("finish_reason") == "length" or fn["name"] != "RESOLVE":
            raise ValueError("incomplete conflict resolution")
        data = json.loads(fn["arguments"], object_pairs_hook=unique)
        if (
            not isinstance(data, dict)
            or set(data) != {"choice"}
            or not isinstance(data["choice"], str)
        ):
            raise ValueError("only the original operation name is allowed")
        key = data["choice"]
        if key == "WITHDRAW":
            return None
        result = decode(self.options[key], t)
        result.update(resolves=self.request)
        return result


def decide(t, model, facts):
    opening = t.plan is None
    roster = None
    stages = ("roster", "relations") if opening else ("update",)
    if opening and t.task.get("panel3562") == "A3":
        stages = ("work",)
    for stage in stages:
        correction = None
        conflict = None
        for attempt in (1,) if t.task.get("evidence_arm") and not opening else (1, 2):
            args = dict(facts, remaining=model.remaining)
            if not t.task.get("panel3562") or (opening and t.task["panel3562"] == "A2"):
                args.update(angles=adaptive.ANGLES, outputs=OUTPUTS)
            req = conflict.wire(args) if conflict else wire(t, args, roster, correction)
            info = ticket(t, req, "resolution" if conflict else stage)
            started = time()
            ans = model("OSA", req)
            t.clock = time()
            if ans.get("stop"):
                t.emit("decision_skipped", "OSA", status="budget", snapshot=info)
                return None
            rid = ans["id"]
            if (
                not isinstance(rid, str)
                or not rid
                or any(
                    e.get("request") == rid and e["event_type"] == "assessment" for e in t.events
                )
            ):
                raise ValueError("replayed decision request")
            meta = dict(
                request=rid,
                tokens=ans["usage"]["total_tokens"],
                started=started,
                attempt=attempt,
                snapshot=info,
            )
            try:
                result = conflict.resolve(t, ans) if conflict else decode(ans, t, roster)
                if result is None:
                    t.emit(
                        "assessment", "OSA", status="withdrawn", resolves=conflict.request, **meta
                    )
                    return None
            except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
                correction = {
                    "error": str(exc)[:350],
                    "instruction": "Correct only the invalid fields. Return the full corrected operation.",
                }
                calls = ans.get("choices") or []
                if len(calls) == 1 and calls[0].get("finish_reason") != "length":
                    raw = [
                        x.get("function")
                        for x in (calls[0].get("message", {}).get("tool_calls") or [])
                        if isinstance(x, dict)
                    ]
                    if raw and len(json.dumps(raw)) < 6000:
                        correction["previous"] = raw
                    if (
                        not opening
                        and not t.task.get("panel3562")
                        and attempt == 1
                        and len(raw) == 2
                        and str(exc) == "invalid combination of operations"
                    ):
                        try:
                            conflict = Resolve(t, raw, rid)
                        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                            # At least one individual proposal needs substantive correction.
                            correction["instruction"] = (
                                "Return a new legal decision. KEEP and ABSTAIN must be standalone."
                            )
                t.emit("assessment", "OSA", status="invalid", reason=correction["error"], **meta)
                continue
            if stage == "roster":
                roster = result
                t.emit("assessment", "OSA", status="selected", roster=roster, **meta)
                break
            result.update(decision_id=rid, base_version=t.graph_version, base_event=len(t.events))
            t.emit("assessment", "OSA", status="accepted", decision=deepcopy(result), **meta)
            return result
        else:
            return None
