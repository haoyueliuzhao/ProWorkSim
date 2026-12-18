"""One event-sourced P,W,G policy. Organization choices do not author Worker content."""

from collections import Counter, deque
from copy import deepcopy
from . import software_factorial_v309 as shared
from . import software_adaptive_opening as opening
from .software_context_builder_v230 import identity
from .software_graph_execution_v230 import CALL_BOUND

SIGNER, PEER, EXTRA = opening.POOL
FIXED, INITIAL, DYNAMIC = "K", "OSA-Initial", "OSA-Dynamic"
ARMS = [FIXED, INITIAL, DYNAMIC]
CORE = """You are the independent Organization Strategy Agent. Maintain one organization
graph against the project facts, unfinished obligations and actual team capabilities.
The eight properties of that graph are D0 membership, D1 duties, D2 work ownership,
D3 collaboration, D4 dependencies, D5 independent verification, D6 integration and delivery,
D7 scheduling and resources. A combination is ONE organizational decision. Optimize the
team's ability to deliver the public task under its remaining budget. Workers alone decide
technical hypotheses, code, tests, commands, files and methods. Do not provide technical
instructions. A claim is not an observation. Use only public facts. Your explanation is
for offline audit only. Respond with exactly one call of the offered function."""
START = (
    CORE
    + """
Choose complementary initial duties. 001 owns the integrated repair and signs. 002 owns
the evidence package you define. Choose its role, public scope and first opportunity.
Add 003 only when it has a different useful product that the receiver can use. Do not
reserve a third seat just because it is available. Prefer a light pair when sufficient.
Make your choices jointly, accounting for handoff, time to integrate, and cost."""
)
UPDATE = (
    CORE
    + """
Compare the current organization with the unfinished work. All signals describe the same
state. Failures, waiting, independent observations, conflicting claims, repetition and
workload changes are possible reasons to reassess fit, never mandates. Consider whether
existing owners can already handle them. Choose KEEP if aligned or no useful change is
available; ABSTAIN if evidence is insufficient. Neither sends advice. Otherwise select
one offered transformation with an executable path, distinct output, producer, recipient
and available opportunity. Consider release when a role has become redundant. Select
one organizational reason and reassessment condition. Do not infer a verified candidate
from a different tree. No action suggestion or technical plan belongs in the decision."""
)

DUTIES = {
    "competing_explanation": (
        "diagnosis",
        "an independently supported explanation of an unresolved behavior",
    ),
    "boundary": (
        "verification",
        "an independent boundary or compatibility verdict on an accessible version",
    ),
    "entrypoint": (
        "diagnosis",
        "evidence of whether the public entry and downstream behavior agree",
    ),
    "confirmation": (
        "confirmation",
        "a bounded independent confirmation; yield when the duty is complete",
    ),
    "test_design": (
        "diagnosis",
        "an independently designed discriminating check for the recipient",
    ),
}
OPTIONAL = {
    "none": None,
    "requirements": "requirement_challenger",
    "compatibility": "regression_auditor",
}
START_SCHEMA = shared.obj(
    dict(
        duty={"enum": list(DUTIES)},
        scope={"enum": ["R1", "R2", "both"]},
        first={"enum": [SIGNER, PEER]},
        third={"enum": list(OPTIONAL)},
        audit_reason=shared.TEXT,
    )
)


def construct(packet, baseline, selection):
    """No generated text enters the worker graph. All products come from the codebook."""
    shared.Draft202012Validator(START_SCHEMA).validate(selection)
    plan = deepcopy(baseline)
    owner, peer = plan["packages"]
    kind, objective = DUTIES[selection["duty"]]
    refs = [x["id"] for x in packet["obligations"]]
    chosen = refs if selection["scope"] == "both" else [selection["scope"]]
    peer.update(
        product=f"{kind}: {objective}",
        requirement_refs=chosen,
        evidence=chosen,
        verify_behavior="Provide a source-bound result to member_001, state unresolved limits and yield when complete.",
    )
    plan["schedule"] = [selection["first"]]
    plan["reason"] = "Initial ownership and complementary duties from the public obligations."
    role = OPTIONAL[selection["third"]]
    if role:
        plan["members"].append(EXTRA)
        owner["support"].append(dict(member=EXTRA, role=role))
        plan["schedule"].append(EXTRA)
        plan["newcomer"] = dict(
            distinct_work=role,
            recipient=SIGNER,
            exit_condition="Contribution delivered or scope exhausted",
            reserved_tokens=CALL_BOUND,
        )
    opening.compile_plan(packet, plan)
    return plan


def legal_menu(state, *, package_access=None):
    packet, products = shared.menu(state, package_access=package_access)
    work = state["organization_graph"]["work"]
    removed = packet.pop("_excluded", {})
    for key, c in list(packet["choices"].items()):
        for op in c["operations"]:
            if op["operation"] in ("DEPEND", "REMOVE_DEPENDENCY", "REORDER"):
                affected = [op.get("task")]
                if op["operation"] == "REORDER":
                    affected.append(op.get("upstream"))
                if any(work.get(t, {}).get("authors") for t in affected):
                    removed[key] = "dependency after authored work"
            if op["operation"] == "VERIFY" and op["member"] in work.get(op.get("task"), {}).get(
                "authors", []
            ):
                removed[key] = "self verification"
        if key in removed:
            del packet["choices"][key]
            del products[key]
    return packet, products, removed


class Strategy:
    """No guidance mailbox. No-op decisions bypass all side effects of native KEEP."""

    def __init__(self, dynamic):
        self.organize = dynamic

    def project(self, actor, card, summary):
        card["public_behavior_summary"] = summary
        return card

    def assess(self, state, ask):
        if not self.organize:
            raise ValueError("Frozen organization")
        packet, products, removed = legal_menu(state)
        trace = []
        if products:
            schema = shared.obj(
                dict(
                    choice={"enum": ["KEEP", "ABSTAIN", *products]},
                    gap={"enum": shared.GAPS},
                    review={"enum": shared.TRIGGERS},
                    audit_reason=shared.TEXT,
                )
            )
            result = shared.query(ask, "organization", UPDATE, packet, schema, trace)
            if not result:
                trace.append(
                    dict(phase="controller_abstention", reason_stage="format", unresolved=[])
                )
                result = dict(choice="ABSTAIN", gap="uncertain", review=shared.TRIGGERS[0])
        else:
            result = dict(choice="KEEP", gap="uncertain", review=shared.TRIGGERS[0])
            trace.append(dict(phase="no_feasible_change", reply=result))
        trace[0]["menu"] = dict(removed=removed, available=list(products))
        k = result["choice"]
        choice = shared.choice_data(state, k, result["gap"], result["review"])
        if k in products:
            choice["product"] = products[k]
        return choice, trace

    def apply(self, w, rt, state, decision):
        k = decision["choice"]
        if not self.organize:
            raise ValueError("Frozen organization")
        if k in ("KEEP", "ABSTAIN"):
            v = w.control()["version"]
            return dict(
                key=state["decision_key"], status=k, version_before=v, version_after=v, completed=[]
            )
        packet, products, _ = legal_menu(state)
        if k not in products or products[k] != decision.get("product"):
            raise ValueError("Unbound assignment")
        return shared.native.apply(w, rt, state, decision)


class Fit:
    """A single change detector over public workload, artifacts, findings and unmet work."""

    def __init__(self):
        self.items = deque(maxlen=5)
        self.seen = set()
        self.queries = {}
        self.last = None
        self.counts = Counter()
        self.outputs = Counter()
        self.last_material = {}
        self.assessment = None

    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        actor = outcome.get("worker_id")
        self.counts[actor] += 1
        decision = outcome.get("decision") or {}
        action = decision.get("action")
        ok = (outcome.get("response") or {}).get("ok")
        info = observation
        if info:
            key = identity(
                {k: v for k, v in info.items() if k not in ("id", "step", "report", "message")}
            )
            if key in self.seen:
                info = None
            else:
                self.seen.add(key)
                self.items.append(deepcopy(info))
                self.outputs[actor] += 1
                self.last_material[actor] = step
        w = graph["work"]
        active = sorted(m for m, s in graph["members"].items() if s == "live")
        unfinished = {t: x for t, x in w.items() if not x["completed"] and not x["children"]}
        blocked = {
            t: [p for p in r["dependencies"] if not w.get(p, {}).get("completed")]
            for t, r in unfinished.items()
        }
        blocked = {t: p for t, p in blocked.items() if p}
        owned = {m: sorted(t for t, r in unfinished.items() if r["owner"] == m) for m in active}
        gaps = set()
        if blocked or pending:
            gaps.add("handoff or dependency outstanding")
        if any(x["owner"] not in active for x in unfinished.values()):
            gaps.add("work without live owner")
        if open_findings:
            gaps.add("unresolved peer evidence")
        if action in ("search_repository", "read_file", "search_file") and ok:
            query = identity([action, decision.get("arguments")])
            others = self.queries.setdefault(query, set())
            if actor not in others and others:
                gaps.add("overlapping investigation")
            others.add(actor)
        if event:
            gaps.add("public progress or coordination change")
        if info:
            if info["kind"] == "claim":
                gaps.add("unconfirmed peer evidence")
            elif info["kind"] == "test":
                if not (info.get("observed") or {}).get("passed"):
                    gaps.add("unresolved validation")
                elif actor != SIGNER:
                    gaps.add("independent result to reconcile")
            elif info["kind"] == "integration":
                gaps.add("integrated version changed")
            else:
                gaps.add("product available for handoff")
        if (
            action
            in ("complete_work", "complete_evidence", "staff_done", "staff_wait", "integrate_patch")
            and ok
        ):
            gaps.add("workload or availability changed")
        # Ordinary actions do not automatically prompt a new decision for a standing gap.
        fingerprint = dict(
            version=graph["version"],
            owners=owned,
            blocked=blocked,
            pending=sorted(pending),
            findings=sorted(open_findings, key=str),
            receipts=[x["id"] for x in self.items],
        )
        # One factual state generates one review even when several sensors
        # describe it or a repeated receipt no longer counts as fresh evidence.
        signal_kind = (event or {}).get("reason")
        solid = identity([fingerprint, signal_kind, "overlapping investigation" in gaps])
        if observation and not info and ("material", solid) in self.seen:
            return None
        if info:
            self.seen.add(("material", solid))
        risk = sorted(gaps)
        if not risk:
            return None
        marker = identity(
            [fingerprint, risk, (event or {}).get("type"), (event or {}).get("reason")]
        )
        if marker == self.last or ("fit", marker) in self.seen:
            return None
        self.last = marker
        self.seen.add(("fit", marker))
        return dict(
            id=marker,
            type="organization_fit",
            step=step,
            member=actor,
            reason="Assess whether the current graph still covers unfinished work.",
            possible_gaps=risk,
            public_signal=event,
            workload=fingerprint,
            members={
                m: dict(
                    opportunities=self.counts[m],
                    public_observations=self.outputs[m],
                    last_material=self.last_material.get(m),
                )
                for m in active
            },
            coordination=dict(
                latest=list(self.items),
                scope="Public observations only. Treat claims as unverified; compare receipt scopes and versions.",
            ),
            previous_assessment=self.assessment,
        )

    def feedback(self, proposal, rec):
        self.assessment = dict(
            status=rec["status"],
            version=rec.get("version_after"),
            review=proposal.get("reevaluate"),
            completed=rec.get("completed", []),
        )
