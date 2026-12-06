"""Compile an opening organization with two live members and an optional third resourced member."""

from collections import Counter, defaultdict
from copy import deepcopy
from jsonschema import Draft202012Validator
from . import software_initial_organization_v266 as old
from . import software_organization_patch_v262 as native

A, B = old.A, old.B
C = "member_003"
POOL = (A, B, C)
TEXT = old.TEXT
IDENT = old.IDENT


def schema(packet):
    obligations = [r["id"] for r in packet["obligations"]]
    refs = obligations + [
        r["id"] for s in ("code", "relations", "confirmed_prerequisites") for r in packet.get(s, [])
    ]
    pack = old.obj(
        dict(
            id=IDENT,
            scope=old.array(old.enum(obligations), minimum=1),
            owner=old.enum(POOL),
            product=TEXT,
            verify_behavior=TEXT,
            support=old.array(
                old.obj(
                    dict(
                        member=old.enum(POOL),
                        role=old.enum([x for x in old.SUPPORT if x != "none"]),
                    )
                )
            ),
            reviewer=old.enum(["none", *POOL]),
            integrator=old.enum(["none", *POOL]),
            evidence=old.array(old.enum(refs), minimum=1),
        )
    )
    edge = old.obj(
        dict(
            upstream=IDENT,
            downstream=IDENT,
            kind=old.enum(["must_wait", "coordinate", "static_reference", "hypothesis"]),
            evidence=old.enum(refs),
        )
    )
    return old.obj(
        dict(
            members=old.array(old.enum(POOL), minimum=2),
            packages=old.array(pack, minimum=1),
            relations=old.array(edge),
            schedule=old.array(old.enum(POOL)),
            final_signer={"const": A},
            newcomer=old.obj(
                dict(
                    distinct_work={"type": "string"},
                    recipient=old.enum(["none", *POOL]),
                    exit_condition={"type": "string"},
                    reserved_tokens=dict(type="integer", minimum=0),
                )
            ),
            reason=TEXT,
            simpler_alternative=TEXT,
        )
    )


def proposal_schema(packet):
    """The model chooses responsibilities. The controller supplies the signing identity."""
    spec = schema(packet)
    props = spec["properties"]
    del props["final_signer"]
    funding = props.pop("newcomer")
    spec["required"] = list(props)
    if packet.get("candidate_member", {}).get("eligible"):
        props["newcomer"] = funding
        spec["allOf"] = [
            {
                "if": {"properties": {"members": {"contains": {"const": C}}}},
                "then": {"required": ["newcomer"]},
                "else": {"not": {"required": ["newcomer"]}},
            }
        ]
    else:
        props["members"]["items"] = old.enum([A, B])
    pack = props["packages"]["items"]
    fields = pack["properties"]
    refs = fields.pop("scope")
    fields["requirement_refs"] = dict(
        refs,
        uniqueItems=True,
        description="Public requirements this product addresses. Other packages may cite them.",
    )
    fields["accountable_for"] = dict(
        refs,
        minItems=0,
        uniqueItems=True,
        description="Requirements primarily owned here. Use [] for an auxiliary product.",
    )
    fields["recipient"] = old.enum(POOL)
    pack["required"] = list(fields)
    return spec


def compile_proposal(packet, proposal):
    if (
        isinstance(proposal, dict)
        and "newcomer" in proposal
        and isinstance(proposal.get("members"), list)
        and C not in proposal["members"]
    ):
        raise ValueError("newcomer: omit funding when member_003 is not joining")
    Draft202012Validator(proposal_schema(packet)).validate(proposal)
    plan = deepcopy(proposal)
    plan["final_signer"] = A
    plan.setdefault("newcomer", fixed(packet)["newcomer"])
    plan["contract"] = "shared-requirements-v296"
    for q in plan["packages"]:
        q["scope"] = q.pop("accountable_for")
    return _compile_validated(packet, plan, revised=True)


def repair_hint(error):
    if hasattr(error, "absolute_path"):
        path = ".".join(map(str, error.absolute_path)) or "$"
        if error.validator in {"minLength", "maxLength", "minItems", "maxItems"}:
            return f"{path}: {error.validator}={error.validator_value}."
        if error.validator == "not" and "newcomer" in error.instance:
            return "newcomer: omit this contract for a two-member team."
        if error.validator == "required":
            missing = [k for k in error.validator_value if k not in error.instance]
            return f"{path}: missing {missing}."
        return f"{path}: violates {error.validator}."
    return str(error).splitlines()[0][:900]


def fixed(packet):
    return dict(
        members=[A, B],
        packages=[
            dict(
                id=old.ROOT_WORK,
                scope=[r["id"] for r in packet["obligations"]],
                owner=A,
                product="Repair and integrate the public issue.",
                verify_behavior="Verify the required user-visible behavior on the final product.",
                support=[],
                reviewer="none",
                integrator="none",
                evidence=[r["id"] for r in packet["obligations"]],
            )
        ],
        relations=[],
        schedule=[],
        final_signer=A,
        newcomer=dict(distinct_work="", recipient="none", exit_condition="", reserved_tokens=0),
        reason="Single accountable root package.",
        simpler_alternative="Current owner continues.",
    )


def compile_plan(packet, offered):
    if isinstance(offered, dict) and offered.get("contract") == "shared-requirements-v296":
        wire = deepcopy(offered)
        del wire["contract"]
        if wire.pop("final_signer") != A:
            raise ValueError("final_signer: controller identity mismatch")
        if C not in wire["members"] and wire["newcomer"] == fixed(packet)["newcomer"]:
            del wire["newcomer"]
        for q in wire["packages"]:
            q["accountable_for"] = q.pop("scope")
        return compile_proposal(packet, wire)
    Draft202012Validator(schema(packet)).validate(offered)
    return _compile_validated(packet, deepcopy(offered), revised=False)


def _compile_validated(packet, p, *, revised):
    members = set(p["members"])
    if len(members) != len(p["members"]) or not {A, B} <= members:
        raise ValueError("Duplicate or unavailable opening members")
    obligations = [r["id"] for r in packet["obligations"]]
    packages = p["packages"]
    if Counter(k for v in packages for k in v["scope"]) != Counter(obligations):
        if revised:
            owners = defaultdict(list)
            for q in packages:
                for ref in q["scope"]:
                    owners[ref].append(q["id"])
            gaps = {ref: owners[ref] for ref in obligations if len(owners[ref]) != 1}
            raise ValueError(
                f"packages[].accountable_for: expected one primary package per requirement; current owners {gaps}"
            )
        raise ValueError("Each obligation needs exactly one accountable package")
    ids = {v["id"] for v in packages}
    if len(ids) != len(packages):
        raise ValueError("Repeated package identity")
    if len(packages) == 1:
        prior = packages[0]["id"]
        packages[0]["id"] = old.ROOT_WORK
        for e in p["relations"]:
            for field in ("upstream", "downstream"):
                if e[field] == prior:
                    e[field] = old.ROOT_WORK
    elif old.ROOT_WORK in ids:
        raise ValueError("Split children need independent identifiers")
    by = {v["id"]: v for v in packages}
    ops = []
    if C in members:
        ops.append(native.op("JOIN", member=C))
    if len(packages) > 1:
        ops.append(
            native.op(
                "SPLIT",
                member=A,
                task=old.ROOT_WORK,
                children=[
                    dict(task_id=v["id"], scope=v["scope"], description=v["product"])
                    for v in packages
                ],
            )
        )
    for v in packages:
        t = v["id"]
        owner = v["owner"]
        review = v["reviewer"]
        integ = v["integrator"]
        links = set()
        if revised:
            if not set(v["scope"]) <= set(v["requirement_refs"]):
                raise ValueError(
                    f"packages[{t}].requirement_refs: must include all accountable_for"
                )
            if v["recipient"] not in members:
                raise ValueError(f"packages[{t}].recipient: choose an active recipient")
            links.add(v["recipient"])
        if (
            owner not in members
            or any(x not in members | {"none"} for x in (review, integ))
            or review == owner
        ):
            raise ValueError("Invalid accountable member or independent reviewer")
        if owner != A:
            ops.append(native.op("OWNER", member=owner, task=t, role="implement"))
            links.add(A)
        for s in v["support"]:
            if s["member"] not in members or s["member"] == owner:
                if revised:
                    raise ValueError(
                        f"packages[{t}].support: {s['member']} must be active and different from {owner}"
                    )
                raise ValueError("Support must have a distinct live member")
            ops.append(native.op("ROLE", member=s["member"], task=t, role=s["role"]))
            links.add(s["member"])
        if review != "none":
            ops.append(native.op("VERIFY", member=review, task=t, role="verify"))
            links.add(review)
        if integ != "none":
            ops.append(native.op("INTEGRATE", member=integ, task=t, role="integrate"))
            links.add(integ)
        for m in sorted(links - {owner}):
            ops.append(native.op("LINK", member=owner, peer=m, task=t))
    deps = {v: set() for v in by}
    confirmed = {c["id"]: c for c in packet["confirmed_prerequisites"]}
    for e in p["relations"]:
        a, b = e["upstream"], e["downstream"]
        if a not in by or b not in by:
            raise ValueError("Unknown dependency endpoint")
        if e["kind"] != "must_wait":
            continue
        proof = confirmed.get(e["evidence"], {})
        if (
            a == b
            or proof.get("upstream_obligation") not in by[a]["scope"]
            or proof.get("downstream_obligation") not in by[b]["scope"]
        ):
            raise ValueError("Blocking dependencies require confirmed public evidence")
        if a in deps[b]:
            raise ValueError("Duplicate dependency")
        deps[b].add(a)
        ops.append(native.op("DEPEND", member=by[b]["owner"], task=b, upstream=a))
    done = set()
    while len(done) < len(deps):
        ready = {t for t, parents in deps.items() if parents <= done} - done
        if not ready:
            raise ValueError("Cyclic dependencies")
        done |= ready
    if any(m not in members for m in p["schedule"]):
        raise ValueError("Inactive scheduled member")
    contract = p["newcomer"]
    if C in members:
        if not packet.get("candidate_member", {}).get("eligible", False):
            raise ValueError("No new worker available")
        if (
            not contract["distinct_work"].strip()
            or not contract["exit_condition"].strip()
            or contract["recipient"] not in {A, B}
            or C not in p["schedule"]
            or not any(
                o.get("member") == C and o["operation"] in {"OWNER", "VERIFY", "ROLE", "INTEGRATE"}
                for o in ops
            )
        ):
            raise ValueError(
                "A new member needs executable work, a receiver, a funded turn and an exit condition"
            )
        if not 0 < contract["reserved_tokens"] <= packet["team_tokens"]:
            raise ValueError(
                "newcomer.reserved_tokens: outside available team budget"
                if revised
                else "New member allowance unavailable"
            )
    elif contract["reserved_tokens"] or contract["recipient"] != "none":
        raise ValueError("Resource reservation without a new member")
    from .software_graph_execution_v230 import CALL_BOUND

    if len(p["schedule"]) * CALL_BOUND > packet["team_tokens"] or (
        C in members and contract["reserved_tokens"] < CALL_BOUND
    ):
        raise ValueError("Insufficient funded opening opportunities")
    ops.extend(native.op("TURN", member=m) for m in p["schedule"])
    return p, ops


def activate(w, rt, packet, offered):
    plan, ops = compile_plan(packet, offered)
    key = native.sha([packet, plan])
    if rt.opportunities or rt.team_budget.snapshot()["held_tokens"]:
        raise ValueError("Opening is past its decision boundary")
    with w.store.lock():
        original = w.store.load()
        w.state = deepcopy(original)
        prior = w.audit_state().get("adaptive_opening")
        if prior:
            if prior["key"] != key:
                raise ValueError("Conflicting opening identity")
            return prior
        before = native.snapshot(w)
        if (
            before["version"] != 0
            or set(before["work"]) != {old.ROOT_WORK}
            or set(before["work"][old.ROOT_WORK]["scope"])
            != {v["id"] for v in packet["obligations"]}
        ):
            raise ValueError("Mismatched initial world")
        native.validate(
            w, rt, "O-DYNAMIC", native.candidate(ops, A, B, "initial public organization")
        )
        history = []
        w._workflow_decision = key
        try:

            def bind_products():
                if plan.get("contract"):
                    for q in plan["packages"]:
                        w.dynamic()["work"][q["id"]].update(
                            requirement_refs=q["requirement_refs"],
                            product_recipient=q["recipient"],
                            expected_product=q["product"],
                        )

            if len(plan["packages"]) == 1:
                bind_products()
            for op in ops:
                native.execute(w, op, plan["reason"])
                if op["operation"] == "SPLIT":
                    bind_products()
                w.control()["version"] += 1
                history.append(dict(operation=op, graph=native.snapshot(w)))
            receipt = dict(
                key=key,
                before=before,
                after=native.snapshot(w),
                operations=ops,
                history=history,
                newcomer=plan["newcomer"],
                source=native.sha(packet),
            )
            w.audit_state()["adaptive_opening"] = receipt
            w._event_dynamic(
                A,
                "initial_organization_frozen",
                graph_key=key,
                source_graph=native.sha(packet),
                version=w.control()["version"],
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
