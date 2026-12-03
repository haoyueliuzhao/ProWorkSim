"""Public, event-driven organization decisions with one field-scoped repair and a separate critic."""

from copy import deepcopy
import json
from jsonschema import Draft202012Validator, ValidationError
from . import software_organization_patch_v262 as graph
from . import software_coding_workflow as incumbent
from .software_public_test_history import named_outcome_comparison

snapshot = graph.snapshot
TEXT = {"type": "string", "minLength": 1}
KINDS = (
    "diagnosis",
    "information",
    "counterexample",
    "code",
    "integration",
    "validation",
    "unblocked_work",
    "resource_release",
)
PROMPT = """You are the independent organization strategist. Workers edit, test, adopt and submit. First identify the public event, the obligation already due and what remains uncertain. Describe a legal next action under KEEP. Compare the information, permissions, dependency order and coordination cost of the best offered alternative with this incumbent path. The generator proposes legal patches; you choose their value. D0 membership, D1 duties, D2 work ownership/scope, D3 communication, D4 prerequisites, D5 validation, D6 integration and handoff, D7 turns and priority. A normal read, an incomplete task or a single failure does not compel change. A third member needs distinct useful work, a receiver and time to finish. Preserve working code and time for final validation. Check prior assignments, actions and adoption before repeating them. KEEP needs a real next worker action. ABSTAIN must name the specific missing public evidence. For CHANGE select an offered patch ID; the controller expands it into the exact graph operations. State the new product relative to what is already known, how and by whom it will be used, how to check it on the correct version, and when to end the duty. A peer workspace success cannot validate a different final candidate. Claims about behavior need an independent public basis. For CHANGE supply product and cost; product.receiver exactly matches the candidate consumer, source is one exact affected package/requirement ID, published patch ID or object_id/version_id. first_tool is a real Worker tool name. For KEEP and ABSTAIN omit both product and cost. Return one function call."""
CRITIC = """Independently compare this organization's proposed change with its KEEP path. Use only the supplied public graph and source evidence. Check whether an independent product is truly missing, receiver can use it, first action and candidate version are feasible, coordination fits, and unnecessary serialization or repeated tests are avoided. For meaningful errors list only the fields that need correction and a specific public reason. If adequate, return no findings. Do not author a replacement solution or use grader knowledge."""
REPAIR = """Repair just the explicitly flagged top-level fields. Preserve every other field. You may choose ABSTAIN when the evidence or capacity cannot justify a change. Use only the supplied state. A repair cannot manufacture permission, a source, test or adoption."""


def obj(props, required=None):
    return {
        "type": "object",
        "properties": props,
        "required": list(props) if required is None else required,
        "additionalProperties": False,
    }


def public_state(w, rt, evidence, arm):
    state = incumbent.public_state(
        w, rt, {k: v for k, v in evidence.items() if k != "event_id"}, arm
    )
    state["candidates"].update(graph.alternatives(w, rt, arm))
    for key, c in list(state["candidates"].items()):
        try:
            graph.validate(w, rt, arm, c)
        except ValueError:
            del state["candidates"][key]
    history = w.audit_state()["patch_journal"]
    previous = next(reversed(history.values()), None) if history else None
    state["project_graph"]["candidate_validation"] = w.final_validation("member_001")
    state["project_graph"]["recent_public_test_receipts"] = [
        {
            k: r[k]
            for k in (
                "test_sequence",
                "worker_id",
                "source_reference",
                "tree_hash",
                "patch_id",
                "execution_status",
                "selection",
                "semantic_status",
            )
        }
        for r in list(w.audit_state()["tests"].values())[-6:]
    ]
    state["project_graph"]["organization_requests"] = [
        deepcopy(r) for r in w.audit_state()["requests"].values() if r["status"] == "pending"
    ]
    comparison = named_outcome_comparison(w.state["software_events"], evidence.get("trigger") or {})
    if comparison:
        state["project_graph"]["test_outcome_comparison"] = comparison
    if previous:
        state["project_graph"]["previous_adjustment"] = {
            k: deepcopy(previous[k]) for k in ("status", "expected", "fulfillment") if k in previous
        }
    state["decision_key"] = graph.sha(
        [
            state["decision_key"],
            evidence.get("event_id"),
            state["project_graph"].get("previous_adjustment"),
            sorted(state["candidates"]),
        ]
    )
    return state


def packet(state):
    pg = state["project_graph"]
    cov = pg.get("coverage") or {}
    selected = {
        k: pg[k]
        for k in (
            "incident",
            "work_event",
            "test",
            "trigger",
            "candidate_validation",
            "recent_public_test_receipts",
            "test_outcome_comparison",
            "previous_adjustment",
            "organization_requests",
            "work_review",
        )
        if pg.get(k)
    }
    selected["evidence_keys"] = list(pg)
    if cov:
        selected["issue"] = cov.get("issue")
        selected["activity"] = cov.get("activity", {})
    return dict(
        project=selected,
        obligations=state["obligation_graph"],
        organization=state["organization_graph"],
        resources=state["resources"],
        keep="Current owners and author history are preserved.",
        choices={
            k: {
                f: c[f]
                for f in (
                    "operations",
                    "producer",
                    "consumer",
                    "artifact",
                    "family",
                    "next_action",
                    "completion_evidence",
                )
                if f in c
            }
            for k, c in state["candidates"].items()
        },
    )


def schema(state):
    live = [m for m, s in state["organization_graph"]["members"].items() if s == "live"]
    return obj(
        dict(
            assessment=obj(
                dict(
                    event=TEXT,
                    evidence={
                        "type": "array",
                        "items": {"enum": list(state["project_graph"])},
                        "minItems": 1,
                        "uniqueItems": True,
                    },
                    confidence={"enum": ["low", "medium", "high"]},
                )
            ),
            current_path=obj(
                dict(actor={"enum": live}, next_action=TEXT, obligation=TEXT, blocker=TEXT)
            ),
            choice={"enum": ["KEEP", "ABSTAIN", *state["candidates"]]},
            comparison=TEXT,
            reevaluate=obj(dict(trigger=TEXT, evidence=TEXT)),
            product=obj(
                dict(
                    kind={"enum": list(KINDS)},
                    new_finding=TEXT,
                    receiver=TEXT,
                    first_tool=TEXT,
                    use_if=TEXT,
                    source=TEXT,
                    verification_input=TEXT,
                    expected=TEXT,
                    independent_basis=TEXT,
                    exit_when=TEXT,
                )
            ),
            cost=obj(
                dict(
                    input_tokens={"type": "integer", "minimum": 0, "maximum": 5000000},
                    output_tokens={"type": "integer", "minimum": 0, "maximum": 5000000},
                    reason=TEXT,
                )
            ),
        ),
        ["assessment", "current_path", "choice", "comparison", "reevaluate"],
    )


def request(system, data, spec, tool="activate_organization"):
    return dict(
        model="deepseek-flash",
        messages=[
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": json.dumps(data, ensure_ascii=False, separators=(",", ":")),
            },
        ],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": tool,
                    "description": "Record the requested structured decision.",
                    "parameters": spec,
                },
            }
        ],
        tool_choice="auto",
        temperature=1.0,
        top_p=1.0,
        thinking={"type": "disabled"},
        stream=False,
        max_tokens=2048,
    )


def wire(state):
    return request(PROMPT, packet(state), schema(state))


def checked(state, d):
    Draft202012Validator(schema(state)).validate(d)
    c = state["candidates"].get(d["choice"])
    if not c:
        if "product" in d or "cost" in d:
            raise ValueError("product/cost belong only to an actual change")
        return None
    if not {"product", "cost"} <= d.keys():
        raise ValueError("CHANGE needs product and cost")
    p = d["product"]
    if p["receiver"] != c["consumer"]:
        raise ValueError("product.receiver must be the candidate consumer")
    ops = c["operations"]
    work = state["organization_graph"]["work"]
    tids = [o["task"] for o in ops if o.get("task") in work]
    refs = {t for t in tids} | {req for t in tids for req in work[t]["scope"]}
    fv = state["project_graph"].get("candidate_validation", {})
    for t in tids:
        for b in state["obligation_graph"].get(t, {}).get("behavior_checks", []):
            if b.get("target_source"):
                sr = b["target_source"]
                refs.add(sr["object_id"] + "/" + sr["version_id"])
    if fv.get("patch_id"):
        refs.add(fv["patch_id"])
    if fv.get("tree_hash"):
        refs.add(fv["tree_hash"])
    refs.update(o["patch"] for o in ops if o.get("patch"))
    if not refs:
        refs = set(work) | set(state["project_graph"])
    if p["source"] not in refs:
        raise ValueError(
            "product.source must be an exact offered package, requirement, version or patch identifier"
        )
    if p["first_tool"] not in {
        "read_file",
        "list_files",
        "read_task",
        "search_repository",
        "locate_work",
        "dynamic_status",
        "begin_work",
        "write_file",
        "replace_file",
        "fix_patch",
        "handoff_patch",
        "integrate_patch",
        "open_patch_review",
        "run_patch_review_tests",
        "run_tests",
        "read_work_event",
        "send_message",
        "record_public_check",
        "complete_work",
        "submit_integration",
        "staff_wait",
    }:
        raise ValueError("product.first_tool must be a current Worker tool name")
    own = {t for t in tids if work[t]["owner"] == c["producer"] and not work[t]["completed"]} | {
        o["task"]
        for o in ops
        if o["operation"] in {"OWNER", "SCOPE_WORK"} and o["member"] == c["producer"]
    }
    if p["first_tool"] in {"begin_work", "write_file", "replace_file", "complete_work"} and not own:
        raise ValueError("product.first_tool requires ownership of the scoped work")
    if p["first_tool"] in {
        "open_patch_review",
        "run_patch_review_tests",
        "integrate_patch",
    } and not (
        any(o.get("patch") for o in ops)
        or fv.get("patch_id")
        or any(
            b.get("target_patch")
            for t in tids
            for b in state["obligation_graph"].get(t, {}).get("behavior_checks", [])
        )
        or any(
            h.get("patch")
            for h in state["project_graph"].get("structural_facts", {}).get("handoffs", [])
        )
    ):
        raise ValueError("product.first_tool requires an existing accessible fixed candidate")
    if p["first_tool"] == "submit_integration" and c["producer"] != "member_001":
        raise ValueError("Wrong final submitter")
    return c


def compile_choice(state, d):
    c = checked(state, d)
    p = d.get("product", {})
    cost = d.get("cost", {})
    event = (state["project_graph"].get("trigger") or {}).get("type", "UNKNOWN")
    anomaly = {
        "failure": "A1",
        "dependency": "A2",
        "integration": "A3",
        "verification": "A4",
        "stalled": "A5",
        "delivery": "A5",
        "normal": "STABLE",
    }.get(event, "UNKNOWN")
    intent = dict(
        assessment=dict(
            anomaly_type=anomaly,
            evidence_refs=d["assessment"]["evidence"],
            current_organization_blocker=d["current_path"]["blocker"],
        ),
        decision=dict(
            action="CHANGE" if c else d["choice"],
            candidate_id=d["choice"] if c else "none",
            reason=d["comparison"],
        ),
        reevaluation=dict(
            trigger=d["reevaluate"]["trigger"], required_evidence=[d["reevaluate"]["evidence"]]
        ),
        coordination_cost=dict(
            estimated_input_tokens=cost.get("input_tokens", 0),
            estimated_output_tokens=cost.get("output_tokens", 0),
            reason=cost.get("reason", "No new coordination requested."),
        ),
    )
    if c:
        intent["change_plan"] = dict(
            intended_use=p["use_if"],
            verification=p["source"]
            + ": "
            + p["verification_input"]
            + " -> "
            + p["expected"]
            + "; "
            + p["independent_basis"],
            failure_condition=p["exit_when"],
            first_action=p["first_tool"] + " for " + p["source"],
            subsequent_actions=[p["new_finding"], p["use_if"]],
            preconditions=[d["current_path"]["obligation"]],
        )
    return graph.prior.structural.compiler.compile_intent(state, intent)


def apply(w, rt, state, d):
    proposal = compile_choice(state, d)
    r = graph.activate(w, rt, state, proposal)
    with w.store.lock():
        w.state = w.store.load()
        entry = w.audit_state()["patch_journal"][state["decision_key"]]
        entry.update(
            decision=deepcopy(d),
            opportunity=rt.opportunities,
            after_sequence=len(w.state["software_events"]),
        )
        for req in state["project_graph"].get("organization_requests", []):
            stored = w.audit_state()["requests"].get(req["id"])
            if stored and stored["status"] == "pending":
                stored.update(
                    status="assessed", decision_key=state["decision_key"], choice=d["choice"]
                )
        w.store.save(w.state)
    if (
        r["status"] == "CHANGE"
        and d.get("product")
        and not getattr(w, "_notified_v263", {}).get(state["decision_key"])
    ):
        c = state["candidates"][d["choice"]]
        notice = {
            "order": state["decision_key"],
            "producer": c["producer"],
            "receiver": c["consumer"],
            "product": d["product"],
            "instruction": "Use an actual patch handoff or send_message with work_product {order,requirement,evidence_sequences} to publish source-bound findings. The recipient can reply with adoption {product,action_sequence} after actually using it. An ordinary message still works.",
        }
        for m in {c["producer"], c["consumer"]}:
            if m in rt.policies and m not in rt.stopped:
                rt.policies[m].conversation.send_message(
                    "Scoped public work order " + json.dumps(notice, ensure_ascii=False)
                )
        if not hasattr(w, "_notified_v263"):
            w._notified_v263 = {}
        w._notified_v263[state["decision_key"]] = True
    return r


def critic_wire(state, d):
    fields = list(schema(state)["properties"])
    spec = obj(
        dict(
            findings={
                "type": "array",
                "maxItems": 5,
                "items": obj(dict(field={"enum": fields}, reason=TEXT)),
            }
        )
    )
    return request(CRITIC, {"state": packet(state), "decision": d}, spec)


def repair_wire(state, d, findings):
    fields = {f["field"] for f in findings}
    full_schema = schema(state)
    message = REPAIR
    if not d:
        # An unparseable first answer has no fields to preserve. A new CHANGE must be
        # expressible together with its product and cost in the single allowed repair.
        repair_schema = full_schema
        repair_schema["allOf"] = [
            {
                "if": {
                    "properties": {"choice": {"not": {"enum": ["KEEP", "ABSTAIN"]}}},
                    "required": ["choice"],
                },
                "then": {"required": ["product", "cost"]},
            }
        ]
        message += (
            " The first answer could not be parsed. Return one complete decision. "
            "Use one short sentence per explanation. For CHANGE include both product and cost; "
            "for KEEP or ABSTAIN omit both."
        )
    else:
        if "choice" in fields:
            fields.update(("product", "cost"))
            message += " A changed choice may entail its product and cost fields."
        repair_schema = obj({k: v for k, v in full_schema["properties"].items() if k in fields}, [])
    return request(
        message,
        {"state": packet(state), "draft": d, "findings": findings},
        repair_schema,
    )


def parse(body):
    calls = body["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1 or calls[0]["function"]["name"] != "activate_organization":
        raise ValueError("Expected one organization decision")
    return json.loads(calls[0]["function"]["arguments"])


def assess(state, ask, *, bind_decision=None, finding_field=None):
    """Every physical call is supplied by the same metered broker. A transport error is not a decision."""
    trace = []

    def call(req, label):
        body = ask(req, label)
        try:
            data = parse(body)
        except (ValueError, TypeError, KeyError, IndexError) as e:
            trace.append({"phase": label, "error": str(e)[:250]})
            return None
        trace.append({"phase": label, "reply": deepcopy(data)})
        return data

    draft = call(wire(state), "draft")
    if not isinstance(draft, dict):
        draft = {}
    if bind_decision:
        draft = bind_decision(state, draft)

    def rules(d):
        try:
            compile_choice(state, d)
            return []
        except ValidationError as e:
            key = next(iter(e.absolute_path), None)
            fields = (
                [key]
                if key in schema(state)["properties"]
                else [k for k in schema(state)["required"] if k not in d]
            )
            if not fields:
                return [{"field": "choice", "reason": e.message[:250]}]
            return [{"field": k, "reason": e.message[:250]} for k in fields]
        except (KeyError, ValueError, TypeError) as e:
            return [
                {"field": k, "reason": str(e)[:250]}
                for k in (("product", "cost") if "cost" in str(e) else ("product",))
            ]

    def review(d, label="critic"):
        req = critic_wire(state, d)
        reply = call(req, label)
        try:
            Draft202012Validator(req["tools"][0]["function"]["parameters"]).validate(reply)
        except ValidationError:
            return None
        findings = reply["findings"]
        if finding_field:
            return [{**f, "field": finding_field(f["field"])} for f in findings]
        return findings

    problems = rules(draft)
    reason_stage = "draft_validation"
    critic_done = False
    if not problems and draft["choice"] not in ("KEEP", "ABSTAIN"):
        problems = review(draft)
        reason_stage = "critic" if problems is not None else "critic_format"
        critic_done = True
    if problems:
        pending = problems
        req = repair_wire(state, draft, problems)
        edits = call(req, "targeted_repair")
        try:
            Draft202012Validator(req["tools"][0]["function"]["parameters"]).validate(edits)
        except ValidationError:
            problems = pending
            reason_stage = "repair_format"
        else:
            initial = draft
            draft = {**draft, **edits}
            if "choice" in edits and edits["choice"] in {"KEEP", "ABSTAIN"}:
                draft.pop("product", None)
                draft.pop("cost", None)
            if bind_decision:
                draft = bind_decision(state, draft)
            problems = rules(draft)
            reason_stage = "repair_validation"
            if not problems and draft["choice"] not in ("KEEP", "ABSTAIN"):
                if critic_done and draft == initial:
                    problems, reason_stage = pending, "unchanged_repair"
                else:
                    label = "repair_review" if critic_done else "critic"
                    problems = review(draft, label)
                    reason_stage = label if problems is not None else label + "_format"
                    if problems is None:
                        problems = pending
    if problems is None or problems:
        msg = "Unresolved critique or deterministic failure after at most one field repair."
        actor = next(m for m, s in state["organization_graph"]["members"].items() if s == "live")
        draft = dict(
            choice="ABSTAIN",
            assessment=dict(
                event=msg, evidence=[next(iter(state["project_graph"]))], confidence="low"
            ),
            current_path=dict(
                actor=actor,
                next_action="Inspect current work and published version",
                obligation="Existing open work",
                blocker=msg,
            ),
            comparison=msg,
            reevaluate=dict(
                trigger="New public evidence", evidence="Executable source-bound organization plan"
            ),
        )
        trace.append(
            {"phase": "controller_abstention", "reason_stage": reason_stage, "unresolved": problems}
        )
    compile_choice(state, draft)
    return draft, trace
