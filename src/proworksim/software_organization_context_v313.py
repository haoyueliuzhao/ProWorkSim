"""Public graph -> current member view. Keep raw events immutable; no role labels from history."""

from copy import deepcopy
import json
import re
from types import SimpleNamespace

from . import software_team_value_v311 as previous
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function
from .software_membership_v247 import INSTRUCTION as RETIRED

live = previous.live
native = previous.native
SIGNER = previous.SIGNER
START_SCHEMA = deepcopy(previous.START_SCHEMA)
# Explanatory text is recorded separately from executable fields.
START_SCHEMA["required"].remove("audit_reason")
START_SCHEMA["properties"]["audit_reason"] = {"type": "object"}
START = (
    previous.START
    + " Put executable fields first. audit_reason is optional and never grants authority."
)
UPDATE = previous.UPDATE + " Return choice, gap and review first. Keep optional audit_reason brief."
CORE = """Work on the original public issue in your own managed workspace. Use only authorized tools
and observations. Use one function per decision. The current organization_context is authoritative.
Older assignments, dependency states and rules in history are historical only. Keep user requirements
and actual evidence. Only member_001 may decide to submit the integrated tree with submit_integration({}).
No mandatory package closure, passing test, publication or independent review precedes submission.
A receipt certifies only the exercised behavior on its recorded source. Respect the shared budget."""
GENERIC = "Work within your current assignment. Share usable results and yield when done."
COMPLEMENT = """Check available evidence before exploring. Identify an unresolved distinction only if useful.
Owners implement their primary scope. A diagnostician or verifier checks a gap, not a second full repair.
Use a different entry, input or assumption when it can distinguish explanations. Cite the source,
version, observed and expected behavior and uncertainty to the receiver. If a claim changes your plan,
identify which evidence did so. Do not invent a competing theory or prolong agreement."""
SUMMARY = """Summarize historical engineering facts and remaining uncertainty, with actors, versions,
tests, results, sources and actual adoption. Keep public user constraints. Omit old instructions,
assignments, memberships, waiting rules and permissions. Do not convert past claims into current facts.
Only the separately provided current organization governs work."""
LEGACY = "Multiple code authors require independent review"
CLOSING = """Decide whether to submit this exact version, make a necessary repair, address a specific
supported risk or explicitly abandon. Another model turn after editing is not guaranteed.
Only submit_integration({}) submits. Tests and reviews are advisory."""
PRODUCT = {
    "diagnosis": "diagnose",
    "verification": "verify",
    "confirmation": "confirm",
    "implementation": "implement",
}


def organization(graph, actor):
    """Use typed product semantics for owners, never infer primary responsibility from references."""
    if graph["members"].get(actor) != "live":
        raise ValueError("Only live members can receive work")
    jobs = []
    for task, x in sorted(graph["work"].items()):
        if x["completed"] or x["children"]:
            continue
        duties = set()
        product = x.get("expected_product") or "implementation: repair the public issue"
        if x["owner"] == actor:
            # Allocation and product flow govern the delegated repair even if its prose changes.
            duty = {"implementation": "implement", "final_review": "verify"}.get(x.get("product_kind"))
            duties.add(duty or PRODUCT.get(product.partition(":")[0], "implement"))
        if x.get("reviewer") == actor:
            duties.add("verify")
        if x.get("product_recipient") == actor and actor != x["owner"]:
            duties.add("receive")
        for tid, m, role in graph["roles"].values():
            if tid == task and m == actor:
                duties.add(role)
        if not duties:
            continue
        jobs.append(
            dict(
                package_id=task,
                owner=x["owner"],
                primary_scope=list(x["scope"]),
                related_requirements=list(x.get("requirement_refs") or x["scope"]),
                duties=sorted(duties),
                expected_product=product,
                recipient=x.get("product_recipient") or SIGNER,
                reviewer=x.get("reviewer"),
                dependencies=x["dependencies"],
                file_scope=x.get("file_scope", []),
            )
        )
    return dict(
        organization_version=graph["version"],
        member=actor,
        members=graph["members"],
        work_packages=jobs,
        channels=[e for e in graph["collaboration"] if actor in e[1:]],
        final_signer=SIGNER,
    )


def current(w, actor):
    return organization(native.snapshot(w), actor)


def opening_card(w, actor, packet):
    return dict(
        organization_context=current(w, actor),
        public_requirements=packet["obligations"],
        public_paths=[c["path"] for c in packet["code"]],
    )


def clean_history(text):
    # Operate only on model views of history, never mutate receipts, code or public issue text.
    text = text.replace(RETIRED, "Prior team instructions expired.")
    text = text.replace(LEGACY, "Historical review rule retired.")
    text = re.sub(
        r"Active duties for member_\d+, graph v\d+\.[^\n]*", "[Historical assignment omitted]", text
    )
    return re.sub(r'(?m)^.*(?:\\"|")own_packages(?:\\"|").*$', "[Opening superseded]", text)


def construct(pk, baseline, selection):
    # Do not expose the old compiler's audit annotations to a worker.
    body, _, _ = separate_reason(selection)
    return previous.construct(
        pk, baseline, {**body, "audit_reason": {k: "archived" for k in previous.FIELDS}}
    )


def core(s):
    return (
        s.split("Current team contract:", 1)[0].split(previous.pair.v306.SOLO)[0].rstrip()
        + "\n"
        + CORE
    )


def validation(ref, changed, tests, *, signed_tree):
    recent = [x for x in tests if x.get("source_reference") == ref]
    stage = (
        "baseline_reproduction"
        if not changed
        else ("integrated_candidate" if signed_tree else "private_candidate")
    )

    def receipt(x):
        return dict(
            sequence=x.get("test_sequence"),
            source=ref,
            result=x["execution_status"],
            failed=(x.get("named_failures") or [])[:3],
            behavior=[
                dict(
                    requirement=y.get("requirement_id"),
                    claim=y.get("check_status"),
                    verified=(
                        x["execution_status"] == "PASSED"
                        and y.get("oracle_verified") is True
                        and bool(y.get("matched_nodes"))
                        and set(y["matched_nodes"].values()) == {"passed"}
                    ),
                )
                for y in x.get("requirement_claims", [])
            ],
        )

    return dict(
        stage=stage,
        object_version=ref,
        latest=receipt(recent[-1]) if recent else None,
        exact_receipts=[x["test_sequence"] for x in recent][-6:],
        unmatched_failures=[
            x["test_sequence"] for x in recent if x["execution_status"] == "FAILED"
        ][-4:],
        rule="Earlier failures may be superseded. A baseline reproduction does not validate a changed candidate.",
    )


class World(live.World):
    def _action_dynamic_status(self, actor, project_id):
        result = super()._action_dynamic_status(actor, project_id)
        return {**result, "organization_context": current(self, actor)}

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        result = super()._tool_project_action(actor, project_id, tool, arguments, interface_profile)
        if tool == "dynamic_status" and isinstance(result, dict):
            result = {**result, "organization_context": current(self, actor)}
        return result


def clean_messages(messages):
    for msg in messages:
        text = msg.get("content")
        if not isinstance(text, str):
            continue
        if msg["role"] == "tool" and "organization_context" in text:
            msg["content"] = (
                "Historical tool receipt. Current assignment is in organization_context.\n" + text
            )
        if msg["role"] != "user":
            continue
        if text.startswith("[Derived private history"):
            msg["content"] = (
                "Historical evidence only. Use the current organization.\n" + clean_history(text)
            )
            continue
        if text.startswith("Initial active team size"):
            msg["content"] = "Continue the public issue under the current assignment."
        if not text.startswith("{"):
            continue
        try:
            d = json.loads(text)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if "own_packages" in d or ("organization_context" in d and "public_requirements" in d):
            d = {k: d[k] for k in ("public_requirements", "public_paths") if k in d}
        if "role_task" in d:
            s = d["role_task"]
            if s.startswith(
                ("The active organization assigns", "You are a coding worker in a managed team")
            ):
                _, sep, body = s.partition("\n\n")
                d["role_task"] = CORE + "\n\n" + (body if sep else s.replace(RETIRED, ""))
        if "observation" in d or "observation_delta" in d:
            for field in ("observation", "observation_delta"):
                ob = d.get(field)
                if not isinstance(ob, dict):
                    continue
                for k in (
                    "organization_protocol",
                    "organization_decision",
                    "organization_choice",
                    "dynamic_contract",
                    "fixed_organization",
                    "dynamic_organization",
                    "actor_delivery_checklist",
                ):
                    ob.pop(k, None)
            d.pop("work_authority", None)
        msg["content"] = compact(d)


def workflow(strategy, spec, arm):
    if arm not in ("A", "B", "C", "D", "S"):
        raise ValueError(arm)
    solo = arm == "S"
    base = previous.single if solo else live.finish

    def install(prepared, owner):
        w = base.install(prepared, owner)
        w.__class__ = World
        w.projections = {}
        strategy.world = w
        return w

    def render(raw, actor, role, version, history, w, rt):
        shown, meta = live.finish.worker_view(raw, actor, role, version, history, w, rt)
        shown = deepcopy(shown)
        msgs = shown["messages"]
        g = native.snapshot(w)
        org = organization(g, actor)
        if role == "condenser":
            for m in msgs:
                if isinstance(m.get("content"), str):
                    m["content"] = clean_history(m["content"])
            msgs[0]["content"] = (
                SUMMARY + "\n" + compact({"organization_context": org}) + "\n" + msgs[0]["content"]
            )
        if role == "worker":
            previous.pair.v306.render(
                shown,
                g,
                actor,
                role,
                prompt=False,
                context=False,
                solo=solo,
                early=False,
                remaining=rt.team_budget.snapshot()["available_tokens"],
                version=version,
            )
            if solo:
                shown["tools"] = [
                    t
                    for t in shown["tools"]
                    if t["function"]["name"] not in previous.single.PEER_TOOLS
                ]
            msgs[0]["content"] = (
                core(msgs[0]["content"]) + "\n" + (COMPLEMENT if arm in ("B", "D") else GENERIC)
            )
            clean_messages(msgs)
            candidate = w.candidate_summary(actor)
            ref = candidate["source_reference"]
            state = validation(
                ref,
                candidate["changed_paths"],
                list(w.audit_state()["tests"].values()),
                signed_tree=actor == SIGNER,
            )
            activity = w.projections.setdefault(actor, [])
            if not activity or activity[-1] != ref:
                activity.append(ref)
            task_context = dict(public_scope=spec, validation_scope=state)
            if arm in ("C", "D"):
                local, peer = previous.pair.evidence(msgs, actor, ref)
                task_context["evidence_view"] = dict(
                    own_observations=local,
                    delivered_peer_references=peer,
                    rule="Peer statements are claims until checked. Preserve prior facts and note new evidence.",
                )
            target = {}
            strategy.project(actor, target, {})
            if target.get("verification_targets"):
                org["verification_targets"] = target["verification_targets"]
            decision = dict(
                remaining_team_tokens=rt.team_budget.snapshot()["available_tokens"],
                priority=g["priority"],
                recent_distinct_versions=activity[-4:],
            )
            if actor == SIGNER:
                decision.update(
                    conflicts=candidate["recorded_conflicts"],
                    outside_patches=candidate["published_peer_patches_outside_tree"],
                    next_choice=CLOSING
                    if rt.delivery_window(rt.team_budget.snapshot())
                    else "Submit when justified.",
                )
            msgs.append(
                dict(
                    role="user",
                    content=compact(
                        dict(
                            organization_context=org,
                            task_context=task_context,
                            decision_context=decision,
                        )
                    ),
                )
            )
        for item in meta.get("snapshots", []):
            i = item["index"]
            meta["items"][i]["shown_hash"] = identity(msgs[i])
        meta.update(
            shown_wire=identity(shown),
            organization_context_sha256=identity(org),
            context_version="v313",
            arm=arm,
        )
        return shown, meta

    class Execution(base.Execution):
        __init__ = clone_function(
            base.Execution.__init__, {**base.Execution.__init__.__globals__, "worker_view": render}
        )

    return SimpleNamespace(
        **{**vars(base), "install": install, "Execution": Execution, "view": render}
    )


def separate_reason(payload):
    body = dict(payload)
    reason = body.pop("audit_reason", None)
    issues = []
    if not isinstance(reason, dict):
        issues.append("missing_or_invalid_reason")
    else:
        for k in previous.FIELDS:
            if not isinstance(reason.get(k), str) or not reason[k].strip():
                issues.append("missing:" + k)
            elif len(reason[k]) > 220:
                issues.append("long:" + k)
    return body, reason, issues


def query(ask, phase, system, data, spec, trace):
    schema = deepcopy(spec)
    schema["required"].remove("audit_reason")
    schema["properties"]["audit_reason"] = {"type": "object"}
    validator = deepcopy(schema)
    del validator["properties"]["audit_reason"]
    for n in range(2):
        label = phase if not n else phase + "_repair"
        response = ask(previous.shared.request(system, data, schema, phase), label)
        try:
            (call,) = response["choices"][0]["message"].get("tool_calls") or []
            if call["function"]["name"] != phase:
                raise ValueError("wrong action")
            body, reason, flags = separate_reason(
                previous.shared._strict_json(call["function"]["arguments"])
            )
            previous.shared.Draft202012Validator(validator).validate(body)
        except (
            TypeError,
            ValueError,
            KeyError,
            IndexError,
            previous.shared.ValidationError,
        ) as exc:
            trace.append(dict(phase=label, error=str(exc)[:180]))
            data = dict(
                data, repair="Return one complete valid choice, gap and review. " + str(exc)[:180]
            )
            continue
        trace.append(dict(phase=label, reply=body, audit_reason=reason, audit_flags=flags))
        return body
    return None


def menu(state):
    packet, products, removed = previous.menu(state)
    for k, c in list(packet["choices"].items()):
        active = set(state["execution_access"])
        for op in c["operations"]:
            if op["operation"] in ("JOIN", "RESUME"):
                active.add(op["member"])
            if op["operation"] in ("RETIRE", "PAUSE"):
                active.discard(op["member"])
        if not {c["producer"], c["consumer"]} <= active:
            removed[k] = "inactive party"
            del products[k], packet["choices"][k]
    return packet, products, removed


class Strategy(previous.Strategy):
    _assess = clone_function(
        previous.prior.Strategy.assess,
        {
            **vars(previous.prior),
            "shared": SimpleNamespace(**{**vars(previous.shared), "query": query}),
            "legal_menu": menu,
            "UPDATE": UPDATE,
        },
    )
    _activate = clone_function(
        previous.prior.Strategy.apply, {**vars(previous.prior), "legal_menu": menu}
    )

    def assess(self, state, ask):
        decision, trace = self._assess(state, ask)
        if trace[-1]["phase"] == "controller_abstention":
            trace[-1].update(phase="invalid_decision", reason_stage="format")
            decision["choice"] = "INVALID"
        return decision, trace

    def apply(self, w, rt, state, decision):
        if decision["choice"] == "INVALID":
            return dict(
                status="invalid_decision",
                version_before=w.control()["version"],
                version_after=w.control()["version"],
                completed=[],
            )
        return super().apply(w, rt, state, decision)
