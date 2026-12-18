"""Organization-only opening and reassignment. No model-authored instructions enter the graph."""

from copy import deepcopy
from types import SimpleNamespace
from . import software_live_fit_v310 as live
from . import software_single_v303 as single
from .software_context_builder_v230 import compact, identity

prior = live.prior
shared = prior.shared
native = shared.native
pair = shared.prior.pair
SIGNER, PEER, EXTRA = prior.opening.POOL
CALL_BOUND = prior.CALL_BOUND
FIXED, INITIAL, DYNAMIC = "K", "I", "D"
DUTIES = {
    "partner_implements": "002 owns the implementation. 001 independently checks, integrates and signs.",
    "parallel_implementation": "Two separable changes, one per worker. Give 002 exactly one requirement. 001 integrates both.",
    "independent_diagnosis": "001 implements. 002 evaluates a material competing explanation if needed.",
    "independent_verification": "001 implements. 002 checks an accessible candidate or provides a discriminating check.",
    "integration_check": "001 implements. 002 checks cross-component effects and compatibility.",
    "bounded_confirmation": "001 implements. 002 confirms a bounded issue and yields if already covered.",
}
OPTIONAL = {
    "none": None,
    "requirements": "requirement_challenger",
    "compatibility": "regression_auditor",
}
COMPARE = """
Compare with leaving the current assignments alone. Identify missing coverage and whether
existing owners have the capacity, access and time to supply it. Compare overlap, distinct
incremental product, production and reception opportunities, handoff and integration cost,
and an observable exit or revision condition. Use concise organizational evidence only."""
START = (
    prior.CORE
    + COMPARE
    + """
Choose the initial organization relative to a simple pair. 001 integrates and signs.
Implementation may be delegated entirely to 002 or divided between 001 and 002. A second
excerpt may restate the same requirement. Split only for separable changes, never just to
use both members. For parallel work scope names 002's one responsibility, for delegated
implementation choose both. Otherwise scope names 002's review focus. Add 003 only for a
distinct, usable additional product. First means first scheduled worker, not a dependency.
Do not write technical instructions in the organizational assessment."""
)
UPDATE = (
    live.UPDATE
    + COMPARE
    + """
Distinguish responsibility for a concrete work package (D2) from supporting its owner (D1).
Consider ownership transfer when an available peer can take a distinct backlog item and
the incumbent can support handover. Preserve prior authorship. Compare doing nothing.
Baseline evidence can reproduce a defect but cannot certify an edited or integrated tree."""
)
FIELDS = (
    "coverage_gap",
    "owner_capacity",
    "overlap",
    "incremental_product",
    "execution_access",
    "integration_cost",
    "exit_condition",
)
COMPARE_SCHEMA = shared.obj(
    {k: {"type": "string", "minLength": 1, "maxLength": 220} for k in FIELDS}
)
START_SCHEMA = shared.obj(
    dict(
        duty={"enum": list(DUTIES)},
        scope={"enum": ["R1", "R2", "both"]},
        first={"enum": [SIGNER, PEER]},
        third={"enum": list(OPTIONAL)},
        audit_reason=COMPARE_SCHEMA,
    )
)
DIAGNOSE = """Read existing evidence first. Explore independently only for a material unresolved
uncertainty. Prefer a different input, entry or downstream consequence that distinguishes
plausible interpretations. No forced alternative. Share the source and version, claim or
hypothesis, observation and receipt if available. Yield when covered or no added value remains."""
WORKER = """Check existing public evidence before new work. Distinguish hypotheses from observations.
For a finding identify the public requirement, version, expected and observed behavior,
and its receipt or source. If using a peer result, identify its source and what changed.
A baseline check is for reproduction only. A later edit or integration needs fresh evidence
for the changed version. Do not delay submission solely to seek another check or approval."""
IMPLEMENT = (
    pair.BUILD
    + " If another member signs, publish and hand off your versioned implementation to the signer."
)
PRODUCTS = {
    "independent_diagnosis": "diagnosis: distinguish an unresolved interpretation with source evidence",
    "independent_verification": "verification: check the identified behavior and distinguish plausible outcomes",
    "integration_check": "verification: evaluate integration across the public entry and downstream behavior",
    "bounded_confirmation": "confirmation: report a bounded check or the existing evidence and yield",
}


def construct(pk, baseline, selection):
    shared.Draft202012Validator(START_SCHEMA).validate(selection)
    duty, scope = selection["duty"], selection["scope"]
    refs = [q["id"] for q in pk["obligations"]]
    if len(set(refs)) != 2 or len(refs) != 2:
        raise ValueError("Two frozen public references required")
    if duty == "parallel_implementation" and scope == "both":
        raise ValueError("Select R1 or R2 for the second implementation, not both")
    if duty == "partner_implements" and scope != "both":
        raise ValueError("Delegating the implementation requires both references")
    g = deepcopy(baseline)
    lead, peer = g["packages"]
    chosen = refs if scope == "both" else [refs[0 if scope == "R1" else 1]]
    peer.update(scope=[], requirement_refs=chosen, evidence=chosen, recipient=SIGNER)
    if duty in PRODUCTS:
        peer.update(
            product=PRODUCTS[duty],
            verify_behavior="Share versioned findings or limitations, then yield.",
        )
    else:
        peer.update(
            id="partner_implementation",
            scope=chosen,
            product="implementation: own the assigned repair and deliver a versioned patch to member_001",
            verify_behavior="Check the assigned behavior and hand off the patch for integration.",
        )
        rest = [k for k in refs if k not in chosen]
        lead.update(
            scope=rest,
            requirement_refs=rest or refs,
            evidence=rest or refs,
            product=(
                "implementation: own the complementary change and integrate the partner patch"
                if rest
                else "verification: independently check and integrate the delegated repair before signing"
            ),
            verify_behavior="Assess the integrated version and decide on final delivery.",
        )
    g.update(
        reason="Initial staffing and product ownership",
        schedule=[selection["first"]],
        simpler_alternative="Fixed pair with a single implementation owner.",
    )
    role = OPTIONAL[selection["third"]]
    if role:
        g["members"].append(EXTRA)
        lead["support"].append(dict(member=EXTRA, role=role))
        g["schedule"].append(EXTRA)
        g["newcomer"] = dict(
            distinct_work=role,
            recipient=SIGNER,
            exit_condition="Distinct contribution delivered or no remaining gap",
            reserved_tokens=CALL_BOUND,
        )
    prior.opening.compile_plan(pk, g)
    return g


def extend_state(w, rt, state, arm):
    """Offer a validated turnover with a real new owner, outgoing handover and scheduled action."""
    if arm != "O-DYNAMIC":
        return state
    graph = native.graph
    work = state["organization_graph"]["work"]
    available = set(state["execution_access"])
    choices = state["candidates"]
    if getattr(w, "coding_products", False):
        from .software_product_flow import takeovers
        choices.update(takeovers(graph, w, rt, work, available, SIGNER))
    for tid, job in work.items():
        src = job["owner"]
        if (
            job["children"]
            or job["authors"]
            or job["completed"]
            or src not in available
            or tid in w.dynamic()["active_work"].values()
            or job.get("file_scope")
            or (
                job["product_kind"] != "implementation"
                if "product_kind" in job
                else job.get("expected_product", "").startswith(
                    ("diagnosis:", "verification:", "confirmation:")
                )
            )
        ):
            continue
        for dst in sorted(available - {src, job["reviewer"]}):
            ops = [
                graph.op("OWNER", member=dst, task=tid, role="implement"),
                graph.op("ROLE", member=src, task=tid, role="handoff"),
                graph.op("LINK", member=dst, task=tid, peer=src),
                graph.op("TURN", member=dst),
            ]
            x = graph.candidate(
                ops, dst, src, "owned versioned implementation with predecessor handoff"
            )
            x.update(
                base_version=w.control()["version"],
                target_version=w.control()["version"] + len(ops),
                reserved_worker_actions=[dst],
            )
            try:
                graph.validate(w, rt, arm, x)
            except (ValueError, KeyError):
                continue
            choices[graph.sha(ops)[:16]] = x
    state["decision_key"] = graph.sha(["v311", state["decision_key"], sorted(choices)])
    return state


def exit_risks(w, member):
    """In addition to the native author, grant, in-flight patch and ownership guards."""
    leaves = w.dynamic()["work"]
    return [
        k
        for k, x in leaves.items()
        if x.get("product_recipient") == member
        and w._task(k)["owner"] != member
        and not w._completion_current(k)
    ]


def menu(state):
    packet, products, removed = live.legal_menu(state)
    for key, choice in list(packet["choices"].items()):
        if any(
            o["operation"] in ("RETIRE", "PAUSE") and state.get("exit_risks", {}).get(o["member"])
            for o in choice["operations"]
        ):
            removed[key] = "unresolved recipient"
            del products[key], packet["choices"][key]
    return packet, products, removed


def assess_query(ask, phase, system, data, spec, trace):
    spec = deepcopy(spec)
    spec["properties"]["audit_reason"] = COMPARE_SCHEMA
    return shared.query(ask, phase, system, data, spec, trace)


class Strategy(live.Strategy):
    solo = False
    assess = live.clone_function(
        prior.Strategy.assess,
        {
            **vars(prior),
            "shared": SimpleNamespace(**{**vars(shared), "query": assess_query}),
            "legal_menu": menu,
            "UPDATE": UPDATE,
        },
    )
    _activate = live.clone_function(prior.Strategy.apply, {**vars(prior), "legal_menu": menu})

    def project(self, actor, card, summary):
        super().project(actor, card, summary)
        w = self.world
        if actor == SIGNER:
            view = w.candidate_summary(actor)
            src = view["source_reference"]
            summary["validation_scope"] = validation_scope(
                src, view["changed_paths"], w.audit_state()["tests"].values()
            )
        for target in card.get("verification_targets", []):
            target["purpose"] = (
                "superseded"
                if target["status"] != "assigned"
                else "baseline reproduction only"
                if target["target"].endswith("/v1")
                else "assigned version only, recheck after integration"
            )
        return card


def validation_scope(src, paths, receipts):
    same = [r for r in receipts if r.get("source_reference") == src]
    return dict(
        tree="changed candidate" if paths else "baseline content",
        exact_receipts=[r["test_sequence"] for r in same][-6:],
        last_result=same[-1]["execution_status"] if same else "none",
        meaning="Only checks of this object and version count here. Scope is limited to tested behavior.",
    )


def workflow(team, spec):
    solo = team.solo
    base = single if solo else live.finish
    role_text = live.clone_function(
        shared.prior.role_text,
        {
            **vars(shared.prior),
            "DIAGNOSE": DIAGNOSE,
            "pair": SimpleNamespace(**{**vars(pair), "BUILD": IMPLEMENT}),
        },
    )

    def install(prepared, owner):
        w = base.install(prepared, owner)
        w.__class__ = live.World
        team.world = w
        return w

    def view(raw, actor, role, version, history, world, runtime):
        shown, meta = live.finish.worker_view(raw, actor, role, version, history, world, runtime)
        shown = deepcopy(shown)
        g = native.snapshot(world)
        remaining = runtime.team_budget.snapshot()["available_tokens"]
        src = world.org_current_identity(actor)["source_reference"]
        pair.v306.render(
            shown,
            g,
            actor,
            role,
            prompt=False,
            context=False,
            solo=solo,
            early=False,
            remaining=remaining,
            version=src,
        )
        msgs = shown["messages"]
        jobs = pair.v306.assignments(g, actor)
        if role == "condenser":
            msgs[0]["content"] = (
                pair.SUMMARY + " Current assignment: " + compact(jobs) + "\n" + msgs[0]["content"]
            )
        if role == "worker":
            if solo:
                shown["tools"] = [
                    t for t in shown["tools"] if t["function"]["name"] not in single.PEER_TOOLS
                ]
            msgs[0]["content"] += (
                "\n" + pair.COMMON + "\n" + role_text(g, actor, jobs) + "\n" + WORKER
            )
            local, peer = pair.evidence(msgs, actor, src)
            card = dict(
                local=dict(actor=actor, source=src, work=jobs, recent_visible_evidence=local),
                collaboration=dict(
                    visible_peer_messages=peer,
                    channels=[x for x in g["collaboration"] if actor in x],
                ),
                organization=dict(
                    version=g["version"],
                    priority=g["priority"],
                    signer=SIGNER,
                    remaining_tokens=remaining,
                ),
            )
            summary = (
                shared.brief(shared.current(world, spec))
                if actor == SIGNER
                else dict(scope="Only your own workspace and expressly granted patch versions.")
            )
            team.project(actor, card, dict(summary, public_scope=spec))
            msgs.append(dict(role="user", content=pair.CONTEXT + "\n" + compact(card)))
        for item in meta.get("snapshots", []):
            i = item["index"]
            meta["items"][i]["shown_hash"] = identity(msgs[i])
        meta.update(
            shown_wire=identity(shown),
            active_role_version=g["version"],
            role_specific=True,
            conditioned_context=True,
        )
        return shown, meta

    class Execution(base.Execution):
        __init__ = live.clone_function(
            base.Execution.__init__, {**base.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(**{**vars(base), "install": install, "Execution": Execution})
