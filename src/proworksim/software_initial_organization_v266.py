"""Compile an issue-conditioned opening organization onto the ordinary managed work graph."""

from collections import Counter
from copy import deepcopy
import json
from jsonschema import Draft202012Validator

from . import software_organization_patch_v262 as graph
from .software_osa_coverage import ROLES

A, B = "member_001", "member_002"
ROOT_WORK = "work_root"
SUPPORT = ["none", "diagnose", "handoff", *sorted(ROLES), "regression_auditor"]
PROMPT = """You are the independent initial organization strategist, before any coding worker acts. Jointly design scoped work and its organization from the original public issue, obligation anchors, initial source and test entry. Two identical workers are active; experience is unknown. Weigh the simplest workable arrangement against additional coordination. Each anchor has exactly one accountable package; several anchors can belong to the same package. For a single package use work_root; for a split invent short unique identifiers. Specify a concrete product and how members coordinate, using native capabilities. The support role, if used, belongs to the non-owner. A reviewer is optional. Verification can be performed by the owner under the ordinary final test contract. Identify the accessible input, user-facing behavior or evidence that makes each product useful. A technical integrator can be appointed for a package; member_001 is the final signer. Choose zero or more startup turns in order. Static imports, issue hypotheses and unconfirmed relations can justify coordination, but only a confirmed prerequisite in the packet may force a wait. Avoid imaginary patch or event IDs. Member 003 is a contingency only and cannot act in this comparison. Indicate any staffing change you would have wanted separately. Return the graph with the submit tool; do not implement the issue."""


def obj(properties):
    return dict(
        type="object", properties=properties, required=list(properties), additionalProperties=False
    )


def array(items, *, minimum=0):
    return dict(type="array", items=items, minItems=minimum)


def enum(values):
    return dict(type="string", enum=list(values))


TEXT = dict(type="string", minLength=1, maxLength=1100)
IDENT = dict(type="string", pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")


def schema(packet):
    ids = [r["id"] for r in packet["obligations"]]
    refs = ids + [
        r["id"] for r in packet["code"] + packet["relations"] + packet["confirmed_prerequisites"]
    ]
    packages = obj(
        dict(
            id=IDENT,
            scope=array(enum(ids), minimum=1),
            owner=enum([A, B]),
            product=TEXT,
            verify_behavior=TEXT,
            support_role=enum(SUPPORT),
            reviewer=enum(["none", A, B]),
            collaborate=dict(type="boolean"),
            integrator=enum(["none", A, B]),
            evidence=array(enum(refs), minimum=1),
        )
    )
    relation = obj(
        dict(
            upstream=IDENT,
            downstream=IDENT,
            kind=enum(["must_wait", "coordinate", "static_reference", "hypothesis"]),
            evidence=enum(refs),
        )
    )
    return obj(
        dict(
            members=dict(
                type="array", items=enum([A, B]), minItems=2, maxItems=2, uniqueItems=True
            ),
            packages=array(packages, minimum=1),
            relations=array(relation),
            final_signer=dict(const=A),
            schedule=dict(type="array", items=enum([A, B]), maxItems=6),
            coordination_cost=TEXT,
            simpler_alternative=TEXT,
            staffing_interest=enum(["retain_two", "consider_join", "consider_pause_or_exit"]),
        )
    )


def baseline(packet):
    ids = [r["id"] for r in packet["obligations"]]
    return dict(
        members=[A, B],
        packages=[
            dict(
                id=ROOT_WORK,
                scope=ids,
                owner=A,
                product="Repair the original issue and integrate the final version.",
                verify_behavior="Run relevant public checks against the original issue on the final tree.",
                support_role="none",
                reviewer="none",
                collaborate=False,
                integrator="none",
                evidence=ids,
            )
        ],
        relations=[],
        final_signer=A,
        schedule=[],
        coordination_cost="Existing team coordination as needed.",
        simpler_alternative="One accountable root package with ordinary peer communication.",
        staffing_interest="retain_two",
    )


def compile_graph(packet, opening):
    Draft202012Validator(schema(packet)).validate(opening)
    packages = opening["packages"]
    ids = [p["id"] for p in packages]
    scopes = [s for p in packages for s in p["scope"]]
    expected = [r["id"] for r in packet["obligations"]]
    if len(set(ids)) != len(ids) or Counter(scopes) != Counter(expected):
        raise ValueError("Each original obligation must belong to exactly one unique package")
    if (len(ids) == 1 and ids != [ROOT_WORK]) or (len(ids) > 1 and ROOT_WORK in ids):
        raise ValueError("One package uses work_root; split children need new IDs")
    ops = []
    if len(ids) > 1:
        ops.append(
            graph.op(
                "SPLIT",
                member=A,
                task=ROOT_WORK,
                children=[
                    dict(task_id=p["id"], scope=p["scope"], description=p["product"])
                    for p in packages
                ],
            )
        )
    for p in packages:
        t = p["id"]
        who = p["owner"]
        peer = B if who == A else A
        if who != A:
            ops.append(graph.op("OWNER", member=who, task=t, role="implement"))
        if p["support_role"] != "none":
            ops.append(graph.op("ROLE", member=peer, task=t, role=p["support_role"]))
        if p["reviewer"] != "none":
            if p["reviewer"] == who:
                raise ValueError("An independent reviewer cannot be the package owner")
            ops.append(graph.op("VERIFY", member=peer, task=t, role="verify"))
        if p["integrator"] != "none":
            ops.append(graph.op("INTEGRATE", member=p["integrator"], task=t, role="integrate"))
        if p["collaborate"]:
            ops.append(graph.op("LINK", member=who, peer=peer, task=t))
        elif (
            who != A
            or p["support_role"] != "none"
            or p["reviewer"] != "none"
            or p["integrator"] not in ("none", who)
        ):
            raise ValueError(
                f"Package {t} has a cross-member handoff or duty; give its participants a collaboration link"
            )
    confirmed = {r["id"]: r for r in packet["confirmed_prerequisites"]}
    parents = {p: set() for p in ids}
    seen = set()
    by_id = {p["id"]: p for p in packages}
    for e in opening["relations"]:
        up, down = e["upstream"], e["downstream"]
        key = (up, down, e["kind"])
        if up not in by_id or down not in by_id or up == down or key in seen:
            raise ValueError("Relation has missing, duplicate or identical endpoints")
        seen.add(key)
        if e["kind"] == "must_wait":
            proof = confirmed.get(e["evidence"], {})
            if (
                proof.get("upstream_obligation") not in by_id[up]["scope"]
                or proof.get("downstream_obligation") not in by_id[down]["scope"]
            ):
                raise ValueError(
                    "Blocking work requires a confirmed prerequisite for these two obligations"
                )
            parents[down].add(up)
            ops.append(graph.op("DEPEND", member=by_id[down]["owner"], task=down, upstream=up))
    ready = set()
    while len(ready) < len(parents):
        new = {k for k, v in parents.items() if v <= ready} - ready
        if not new:
            raise ValueError("Blocking dependency cycle")
        ready.update(new)
    ops.extend(graph.op("TURN", member=m) for m in opening["schedule"])
    return ops


def activate(w, rt, packet, opening, source_digest):
    """All initial edits enter the same versioned graph consumed by the dynamic policy."""
    ops = compile_graph(packet, opening)
    key = graph.sha([source_digest, opening])
    if rt.opportunities or rt.team_budget.snapshot()["held_tokens"]:
        raise ValueError("Opening graph belongs before the first worker action")
    with w.store.lock():
        original = w.store.load()
        w.state = w.store.load()
        previous = w.audit_state().get("opening_v266")
        if previous:
            if previous["key"] != key:
                raise ValueError("Conflicting opening replay")
            return deepcopy(previous)
        before = graph.snapshot(w)
        if (
            set(before["work"]) != {ROOT_WORK}
            or before["version"] != 0
            or set(before["work"][ROOT_WORK]["scope"]) != {r["id"] for r in packet["obligations"]}
        ):
            raise ValueError("Opening world does not match the initial public task")
        graph.validate(w, rt, "O-FIXED", graph.candidate(ops, A, B, "public opening graph"))
        w._workflow_decision = key
        try:
            for op in ops:
                graph.execute(w, op, "Initial organization for the public issue")
                w.control()["version"] += 1
            after = graph.snapshot(w)
            receipt = dict(
                key=key,
                project_graph_digest=source_digest,
                organization_hash=graph.sha(opening),
                source_version=before["version"],
                native_version=after["version"],
                before=before,
                after=after,
                operations=ops,
                worker_opportunities=rt.opportunities,
            )
            w.audit_state()["opening_v266"] = receipt
            w._event_dynamic(
                A,
                "initial_organization_frozen",
                graph_key=key,
                source_graph=source_digest,
                version=after["version"],
            )
            w.store.save(w.state)
        except Exception:
            w.state = original
            w.store.save(original)
            raise
        finally:
            del w._workflow_decision
    rt.sync_members()
    return receipt


def worker_brief(packet, opening):
    public = dict(
        original_obligations=packet["obligations"],
        source_files=packet["code"],
        static_imports=packet["relations"],
        initial_packages=opening["packages"],
        initial_relations=opening["relations"],
        initial_turns=opening["schedule"],
        final_signer=opening["final_signer"],
    )
    return (
        "Opening project and work assignments. These are the initial duties. Follow subsequent versioned decisions and current dynamic_status. A source path, version, object ID or tree hash is not a published patch ID. For your own workspace omit patch_id. For peer work first obtain the published patch ID from org_status or an addressed handoff. Cite your actual work order and requirement when sending a structured product. "
        + json.dumps(public, ensure_ascii=False, separators=(",", ":"))
    )
