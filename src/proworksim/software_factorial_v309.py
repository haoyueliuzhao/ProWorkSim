"""v309. Two independent factors. No free-form OSA text is projected into a work order."""

import json
from types import SimpleNamespace

from jsonschema import Draft202012Validator, ValidationError
from . import software_assignment_policy as native
from . import software_coordination_v308 as prior
from .software_osa_decision_v263 import obj, request
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function
from .model_policy import _strict_json

ARMS = {"A": (False, False), "B": (True, False), "C": (False, True), "D": (True, True)}
ORGANIZE = """You are the Organization Strategy Agent. Workers choose all technical methods.
Use public evidence to assess organization only. Do not debug, prescribe code, files, commands,
tests or technical steps. Look for uncovered work, duplication, access, competing duties,
unused capacity, unmet dependencies and missing recipients. Compare the current graph with the
offered transformations: D0 membership, D1 duties, D2 ownership, D3 collaboration, D4 dependencies,
D5 verification, D6 integration and delivery, D7 scheduling. Change only for distinct useful
work or a justified release, with actual access and time to deliver. Check affected members,
packages, recipient and access to the required version. A passing result on another tree is not
candidate verification. A claimant is not an independent verifier of their claim.
An observation alone does not require reorganization. Choose KEEP for adequate organization or
ABSTAIN if evidence is insufficient. Both preserve the graph silently. For a change choose one
exact offered ID. The controller binds the listed duties, product, recipients and resources.
Select an organizational reason and reassessment condition. Explain only the organizational
tradeoff for the audit, never give an instruction. Return exactly one function call."""
GUIDE = """You provide optional technical guidance for this research control only. Use the public
issue, execution receipts and reported limitations. Offer at most one specific, feasible
technical suggestion to a current worker within their existing duties. Distinguish observations
from hypotheses and respect version access. Do not assign roles, change priorities, transfer
ownership, grant access or require approval. If there is no useful new suggestion choose NONE.
Return exactly one function call."""
WORKER = """Use public evidence to check observable behavior and compatibility. Independently
consider a competing explanation, boundary or downstream path when useful. A modified assertion
can no longer certify the old expectation by itself. Identify changes in what is tested.
Report actual source, input, expected and observed result and gaps. A baseline pass or an
unverified claim does not certify the candidate. No extra check or approval is required to submit."""
GAPS = [
    "adequate",
    "uncertain",
    "uncovered obligation",
    "duplicate work",
    "missing access",
    "blocked handoff",
    "unbalanced load",
    "missing independent evidence",
    "release completed duty",
]
TRIGGERS = [
    "new public evidence",
    "candidate version changes",
    "handoff outcome",
    "workload changes",
    "duty fulfilled",
    "access changes",
]
TEXT = {"type": "string", "minLength": 1, "pattern": r"\S"}


def choice_data(state, key, gap, trigger):
    """Only controller vocabulary and graph-owned values cross the organization boundary."""
    target = state["candidates"].get(key)
    actor = next(m for m, x in state["organization_graph"]["members"].items() if x == "live")
    d = dict(
        choice=key,
        assessment=dict(
            event=gap,
            evidence=["trigger"]
            if "trigger" in state["project_graph"]
            else [next(iter(state["project_graph"]))],
            confidence="medium",
        ),
        current_path=dict(
            actor=actor,
            next_action="No technical instruction",
            obligation="Existing public work obligations",
            blocker=gap,
        ),
        comparison=gap,
        reevaluate=dict(trigger=trigger, evidence="Public record of " + trigger),
    )
    if target:
        artifact = target["artifact"]
        d["comparison"] = (
            gap + "; " + target["producer"] + " supplies " + artifact + " to " + target["consumer"]
        )
        d["cost"] = dict(
            input_tokens=0,
            output_tokens=0,
            reason="No monetary estimate from OSA. Native budget and scheduling feasibility are checked separately.",
        )
    return d


def menu(state, *, package_access=None):
    packet = native.packet(state)
    packet["project"]["trigger"] = state["project_graph"].get("trigger", {})
    packet["project"]["completed_public_cases"] = state["project_graph"].get(
        "completed_public_cases", []
    )[-4:]
    packet["project"]["public_coverage"] = state["project_graph"].get("public_coverage", {})
    feasible = {}
    excluded = {}
    options = {}
    for key, c in packet["choices"].items():
        ops = c["operations"]
        by_task = [o["task"] for o in ops if "task" in o]
        kind = "information"
        if any(o["operation"] == "VERIFY" for o in ops):
            kind = "validation"
        elif any(
            o.get("role") in ("diagnose", "entrypoint_reviewer", "requirement_challenger")
            for o in ops
        ):
            kind = "diagnosis"
        elif any(o.get("role") in ("independent_test_designer", "regression_auditor") for o in ops):
            kind = "counterexample"
        elif any(o["operation"] in ("SCOPE_WORK", "OWNER") for o in ops):
            kind = "code"
        elif native.administrative(ops):
            kind = "resource_release"
        access = c.get("test_access") or {}
        target = state["project_graph"].get("candidate_validation") or {}
        # A verdict on an existing candidate needs actual access. A test design can
        # still be sent to the owner when the designer lacks the owner's tree.
        if kind == "validation" and package_access is not None:
            if any(package_access(state, op) not in {"same_tree", "granted_patch"}
                   for op in ops if op["operation"] == "VERIFY"):
                continue
        elif kind == "validation" and target.get("source_reference"):
            path = packet["final_test_access_by_producer"].get(c["producer"]) or {}
            if not path.get("can_test_in_own_workspace") and target.get("patch_id") not in (
                access.get("reviewable_patches") or []
            ):
                continue
        for step in c["first_steps"]:
            if "dynamic_status" not in step["tools"]:
                continue
            refs = sorted(step["sources"], key=lambda r: (r not in by_task, r))
            for ref in refs:
                # Status is an administrative access witness, never a selected test or edit.
                d = choice_data(state, key, GAPS[2], TRIGGERS[0])
                d["product"] = dict(
                    kind=kind,
                    receiver=c["consumer"],
                    first_tool="dynamic_status",
                    source=ref,
                    new_finding=c["artifact"],
                    use_if="Relevant to the assigned public obligation",
                    expected=c["artifact"],
                    verification_input="Version and scope of the assigned product",
                    independent_basis="Public evidence for the assigned scope",
                    exit_when="Product received or need withdrawn",
                )
                try:
                    native.compile_choice(state, d)
                except ValidationError as exc:
                    excluded[key] = "schema: " + ".".join(map(str, exc.absolute_path))
                    continue
                except (ValueError, KeyError, TypeError) as exc:
                    excluded.setdefault(key, type(exc).__name__ + ": " + str(exc)[:160])
                    continue
                feasible[key] = d["product"]
                options[key] = {
                    k: c[k]
                    for k in ("operations", "producer", "consumer", "artifact", "test_access")
                    if k in c
                }
                break
            if key in feasible:
                break
    # Kept in the audit trace, removed before rendering the decision prompt.
    packet["_excluded"] = {k: excluded.get(k, "no accessible route or first action")
                            for k in packet["choices"] if k not in options}
    packet["choices"] = options
    return packet, feasible


def query(ask, phase, system, data, spec, trace):
    for attempt in range(2):
        label = phase if not attempt else phase + "_repair"
        wire = request(system, data, spec, phase)
        # Don't swallow transport failures or charge a request a second time.
        response = ask(wire, label)
        try:
            (call,) = response["choices"][0]["message"].get("tool_calls") or []
            if call["function"]["name"] != phase:
                raise ValueError("Wrong function")
            payload = _strict_json(call["function"]["arguments"])
            Draft202012Validator(spec).validate(payload)
        except (ValueError, ValidationError, KeyError, TypeError, IndexError) as exc:
            error = str(exc)[:220]
            trace.append(dict(phase=label, error=error))
            data = dict(data, repair="Resubmit the entire object once, no extra keys. " + error)
            continue
        trace.append(dict(phase=label, reply=payload))
        return payload
    return None


class Factors:
    def __init__(self, arm):
        self.guide, self.organize = ARMS[arm]
        self.notes = {}
        self.buffer = {}

    def assess(self, state, ask):
        trace = []
        packet, feasible = menu(state)
        d = choice_data(state, "KEEP", GAPS[0], TRIGGERS[0])
        if self.organize:
            spec = obj(
                dict(
                    choice={"enum": ["KEEP", "ABSTAIN", *feasible]},
                    gap={"enum": GAPS},
                    review={"enum": TRIGGERS},
                    audit_reason=TEXT,
                )
            )
            selected = query(ask, "organization", ORGANIZE, packet, spec, trace)
            if selected:
                key = selected["choice"]
                d = choice_data(state, key, selected["gap"], selected["review"])
                if key in feasible:
                    d["product"] = feasible[key]
            else:
                d = choice_data(state, "ABSTAIN", GAPS[1], TRIGGERS[0])
                trace.append(
                    dict(
                        phase="controller_abstention",
                        reason_stage="organization_format",
                        unresolved=[],
                    )
                )
        if self.guide:
            # Neither the organization draft nor its menu is transmitted to the adviser.
            guide = {
                k: packet[k]
                for k in (
                    "project",
                    "obligations",
                    "organization",
                    "resources",
                    "final_test_access_by_producer",
                )
            }
            recipients = sorted(state["execution_access"])
            spec = obj(dict(recipient={"enum": ["NONE", *recipients]}, suggestion=TEXT))
            try:
                rec = query(ask, "guidance", GUIDE, guide, spec, trace)
            except Exception as exc:
                if type(exc).__name__ != "DecisionBudget" or not self.organize:
                    raise
                rec = None
                trace.append(dict(phase="guidance", error="budget"))
            if rec and rec["recipient"] != "NONE":
                self.buffer[state["decision_key"]] = rec
        return d, trace

    def apply(self, w, rt, state, d):
        key = state["decision_key"]
        if self.organize and d["choice"] in state["candidates"]:
            rec = native.apply(w, rt, state, d)
        else:
            if d["choice"] not in ("KEEP", "ABSTAIN"):
                raise ValueError("Graph mutation outside enabled channel")
            version = w.control()["version"]
            rec = dict(
                status=d["choice"],
                version_before=version,
                version_after=version,
                completed=[],
                key=key,
            )
        note = self.buffer.pop(key, None)
        if note and self.guide:
            recipient = note["recipient"]
            if (
                recipient in w.available_workers()
                and recipient not in rt.stopped
                and recipient not in rt.work_ended
            ):
                self.notes[recipient] = dict(decision=key, suggestion=note["suggestion"])
                rec["guidance_recipient"] = recipient
        rec["organization_enabled"] = self.organize
        rec["guidance_enabled"] = self.guide
        return rec

    def project(self, actor, card, summary):
        card["public_behavior_summary"] = summary
        if self.guide and actor in self.notes:
            card["optional_technical_guidance"] = self.notes.pop(actor)
        return card


def coverage(spec, ref, tests, peer_open=()):
    """Many-to-many requirement evidence. Unmapped green selections are never positive proof."""
    links = []
    old = []
    failed = []
    green = set()
    contested = set()
    neutral = []
    for r in tests:
        seq = r["test_sequence"]
        if not ref or r.get("source_reference") != ref:
            old.append(seq)
            continue
        if r.get("execution_status") == "FAILED":
            failed.append(seq)
        if not r.get("requirement_claims"):
            neutral.append(seq)
        for c in r.get("requirement_claims", []):
            rid = c.get("requirement_id")
            matching = [
                k
                for k, v in spec.items()
                if rid in v["requirements"]
                and c.get("public_input") == v["input"]
                and c.get("expected_result") == v["expected"]
                and c.get("check_path") in r.get("selected_files", [])
            ]
            ok = (
                r.get("execution_status") == "PASSED"
                and c.get("oracle_verified") is True
                and bool(c.get("matched_nodes"))
                and set(c["matched_nodes"].values()) == {"passed"}
            )
            if ok:
                green.update(matching)
            elif c.get("check_status") == "matched_check_failed":
                contested.update(matching)
            links.append(
                dict(
                    receipt=seq,
                    member=r.get("worker_id"),
                    requirement=rid,
                    entry=c.get("check_path"),
                    input=c.get("public_input"),
                    expected=c.get("expected_result"),
                    observed=r.get("execution_status"),
                    matched=matching,
                    verified=ok and bool(matching),
                )
            )
    green -= contested
    states = {}
    for rid in sorted({r for v in spec.values() for r in v["requirements"]}):
        needed = {k for k, v in spec.items() if rid in v["requirements"]}
        found = needed & green
        states[rid] = dict(
            status="VERIFIED"
            if found == needed
            else "PARTIALLY_VERIFIED"
            if found
            else "UNVERIFIED",
            supported=sorted(found),
            unresolved=sorted(needed - found),
        )
    return dict(
        source=ref,
        requirements=states,
        links=links,
        other_version_receipts=old,
        failed_receipts=failed,
        unmapped_receipts=neutral,
        open_peer_findings=list(peer_open),
    )


def current(world, spec):
    ref = world.org_current_identity("member_001")["source_reference"]
    a = world.audit_state()
    peer = [
        x.get("sequence", i)
        for i, x in a.get("peer_findings", {}).items()
        if x.get("status") == "open" and x.get("recipient") == "member_001"
    ]
    return coverage(spec, ref, a.get("tests", {}).values(), peer)


def brief(summary):
    return dict(
        source=summary["source"],
        requirements=summary["requirements"],
        other_version_count=len(summary["other_version_receipts"]),
        other_version_examples=summary["other_version_receipts"][-4:],
        failed_receipts=summary["failed_receipts"][-6:],
        unmatched_count=len(summary["unmapped_receipts"]),
        open_peer_findings=summary["open_peer_findings"][-6:],
        meaning="Only public matched checks. Unverified may mean missing or unrecognized evidence. Informational; the signer decides whether to submit.",
    )


def workflow(factors, spec):
    # Every condition starts with the identical role prompt, observation, and SDK tools.
    stack = prior.workflow("B")
    base = stack.Execution.__init__.__globals__["worker_view"]

    def view(raw, actor, role, version, history, world, runtime):
        shown, meta = base(raw, actor, role, version, history, world, runtime)
        if role != "worker":
            return shown, meta
        shown["messages"][0]["content"] += "\n" + WORKER
        last = shown["messages"][-1]
        header, body = last["content"].split("\n", 1)
        card = json.loads(body)
        if actor == "member_001":
            summary = brief(current(world, spec))
        else:
            # Never reveal another member's private tree or unaddressed findings.
            summary = {"scope": "Your own workspace only. The signer sees the integrated version."}
        summary["public_scope"] = spec
        factors.project(actor, card, summary)
        last["content"] = header + "\n" + compact(card)
        for record in meta.get("snapshots", []):
            i = record["index"]
            meta["items"][i]["shown_hash"] = identity(shown["messages"][i])
        meta["shown_wire"] = identity(shown)
        return shown, meta

    class Execution(stack.Execution):
        __init__ = clone_function(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(**{**vars(stack), "Execution": Execution})
