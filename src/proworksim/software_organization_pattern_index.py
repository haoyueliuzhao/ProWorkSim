"""Index source-bound organization transitions. The retriever has no world mutation interface."""

from collections import Counter, defaultdict
from .software_organization_experience import identity
from .software_organization_patch_v247 import DIMENSIONS
from .software_organization_patch_v262 import EXTRA
from .software_obligation_inconsistencies import observe

DIMS = tuple(f"D{i}" for i in range(8))
REGISTRY = {**DIMENSIONS, **EXTRA}
NEEDS = {
    "repeat": ("diagnosis", ("D1", "D3", "D7")),
    "regression": ("validate", ("D5", "D6")),
    "regression_signal": ("validate", ("D5",)),
    "handoff": ("handoff", ("D3", "D6", "D7")),
    "dependency": ("dependency", ("D4", "D7")),
    "verification": ("validate", ("D5", "D3")),
    "wrong_review_version": ("validate", ("D5", "D6")),
    "conflict": ("integration", ("D6", "D3")),
    "permission": ("responsibility", ("D1", "D2")),
    "orphaned": ("responsibility", ("D0", "D2")),
    "duplicate_ownership": ("responsibility", ("D2",)),
    "charged_without_visible_action": ("capacity", ("D0", "D7")),
    "contradictory_verification": ("validate", ("D5",)),
}
FAMILIES = {
    "retain": (
        "current owner has an accessible next action on an open obligation",
        "specific unresolved access or coordination blocker",
        "continue the evidenced work and return a version-bound result",
    ),
    "diagnosis": (
        "another live member can obtain independent evidence about an unresolved cause",
        "same check and evidence already available to the owner",
        "a distinct diagnosis sent to the owner for a discriminating check",
    ),
    "validate": (
        "there is a specific unverified behavior/version and an authorized way to acquire it",
        "equivalent current-version coverage already exists",
        "a verdict on the named version returned to the owner",
    ),
    "handoff": (
        "a known product and recipient need an exchange",
        "recipient already has the exact usable version",
        "delivery of a specific product to its intended consumer",
    ),
    "responsibility": (
        "work scope is uncovered, duplicated or assigned to an unavailable owner",
        "an existing owner has executable responsibility for the same scope",
        "one accountable owner for each preserved obligation",
    ),
    "membership": (
        "workload, independent duties and budget support a membership change",
        "new member duplicates work or departing member retains untransferred duties",
        "executable independent assignment or completed succession",
    ),
    "dependency": (
        "a named downstream obligation is blocked on an actual prerequisite",
        "order of code changes alone is the only evidence of dependency",
        "producer and downstream owner agree on an identifiable unlock condition",
    ),
    "integration": (
        "there is a concrete version or merge conflict to integrate",
        "another private tree cannot be acquired under current grants",
        "integrated source with same-version verification and a named signer",
    ),
    "coordination": (
        "a specific cooperative step has a named producer and receiver",
        "activity or generic advice alone",
        "source-linked evidence of a usable handoff",
    ),
}


def vector(ops):
    cols = {d: [] for d in DIMS}
    for i, o in enumerate(ops):
        k = o["operation"]
        d = REGISTRY.get(k)
        if not d or d != o.get("dimension"):
            raise ValueError("Unmapped or inconsistent native operation " + k)
        cols[d].append(i)
    return {k: dict(changed=bool(v), positions=v) for k, v in cols.items()}


def family(ops):
    kinds = {o["operation"] for o in ops}
    for keys, f in [
        ({"JOIN", "RETIRE", "PAUSE", "RESUME"}, "membership"),
        ({"HANDOFF", "INTEGRATE"}, "integration"),
        ({"DEPEND", "REMOVE_DEPENDENCY", "REORDER"}, "dependency"),
        ({"SCOPE_WORK", "OWNER", "SPLIT", "MERGE"}, "responsibility"),
        ({"VERIFY"}, "validate"),
        ({"ROLE"}, "diagnosis"),
        ({"LINK"}, "handoff"),
    ]:
        if keys & kinds:
            return f
    return "coordination" if ops else "retain"


def projection(s):
    org = s["organization_graph"]
    g = s["project_graph"]
    work = org["work"]
    facts = []
    for m in observe(s):
        name, ds = NEEDS.get(m["kind"], ("coordination", ()))
        facts.append(
            dict(
                problem=name,
                dimensions=list(ds),
                scope=m["scope"],
                source=m["source_id"],
                confidence="candidate",
                alternative=m["alternative"],
            )
        )
    for k, w in work.items():
        owner = w.get("owner")
        access = (s.get("execution_access") or {}).get(owner, {})
        nextsteps = (g.get("owner_next_steps") or {}).get(owner, {})
        writable = k in nextsteps.get("writable", []) or k in access.get("writable_packages", [])
        current = g.get("candidate_validation") or {}
        version = current.get("source_reference")
        existing_test = next(
            (
                v
                for v in reversed(g.get("recent_public_test_receipts") or [])
                if v.get("worker_id") == owner
                and v.get("source_reference") == version
                and v.get("selection")
            ),
            None,
        )
        scope_receipt = (g.get("work_review") or {}).get("latest_scoped_receipts", {}).get(k, {})
        concrete = bool(
            version
            and current.get("target_member") == owner
            and (existing_test or current.get("patch_id") or owner in w.get("authors", []))
        )
        if (
            not w.get("completed")
            and org["members"].get(owner) == "live"
            and writable
            and (concrete or scope_receipt.get("patch"))
        ):
            facts.append(
                dict(
                    problem="retain",
                    dimensions=[],
                    scope=k,
                    source=identity([owner, k, nextsteps, version, existing_test, scope_receipt]),
                    confidence="feasible_path",
                    alternative="Feasible work may still fail to address the issue.",
                )
            )
    for r in g.get("organization_requests") or []:
        if r.get("status") == "pending" and r.get("task") in work and r.get("blocker"):
            facts.append(
                dict(
                    problem="responsibility",
                    dimensions=["D1", "D2", "D3"],
                    scope=r["task"],
                    source=identity(r),
                    confidence="participant_claim",
                    alternative="A different already-available action could suffice.",
                )
            )
    cue = sorted({v["problem"] for v in facts})
    # Distinguish neutral observation, evidence of progress, and an actually executable KEEP path.
    tests = g.get("recent_public_test_receipts") or []
    tags = set(cue)
    if any(v.get("execution_status") == "FAILED" for v in tests):
        tags.add("observed_failure")
    if any(v.get("execution_status") == "PASSED" for v in tests):
        tags.add("observed_pass")
    if any(w.get("authors") for w in work.values()):
        tags.add("authored_candidate")
    if len([w for w in work.values() if not w.get("children")]) > 1:
        tags.add("multiple_leaves")
    if g.get("incident"):
        tags.add("incident_receipt")
    if g.get("channel_requests"):
        tags.add("requested_exchange")
    return dict(
        tags=sorted(tags),
        mismatches=facts,
        dimensions=sorted({d for f in facts for d in f["dimensions"]}),
        live=sum(v == "live" for v in org["members"].values()),
        project=identity(g),
        work=identity(s["obligation_graph"]),
        organization=identity(org),
        resources=s.get("resources", {}),
    )


def ordered_shape(ops):
    """Exclude historical actor IDs/paths, keep operation semantics, order and multiplicity."""
    return tuple((o["dimension"], o["operation"], o.get("role", "")) for o in ops)


def patterns(cases):
    groups = defaultdict(list)
    edges = []
    for e in cases:
        context = e["state"]["tags"]
        f = e["family"]
        constraint = next(
            (
                s
                for s in (
                    f,
                    "incident_receipt",
                    "requested_exchange",
                    "observed_failure",
                    "observed_pass",
                    "multiple_leaves",
                    "authored_candidate",
                )
                if s in context
            ),
            "no_specific_signal",
        )
        groups[e["stage"], ordered_shape(e["operations"]), constraint].append(e)
    out = {}
    for (stage, shape, cue), es in sorted(groups.items()):
        f = es[0]["family"]
        pid = identity([stage, shape, cue])[:18]
        required, exclude, product = FAMILIES[f]
        counter = [
            e["id"]
            for e in es
            if e["actual"]["formed"] is False or e["actual"]["verified"] is False
        ]
        for e in es:
            edges.append([e["id"], "INSTANCE_OF", pid])
            if e["id"] in counter:
                edges.append([e["id"], "CONTRADICTS", pid, "unconditional_product_claim_only"])
            elif e["actual"]["verified"] is True:
                edges.append([e["id"], "SUPPORTS", pid, "observed_mechanism_only"])
        edges.append([pid, "REQUIRES", required])
        out[pid] = dict(
            id=pid,
            stage=stage,
            level="L2",
            family=f,
            shape=shape,
            dimensions=es[0]["dimensions"],
            context=cue,
            requires=required,
            excludes=exclude,
            expected=product,
            sources=[e["id"] for e in es],
            counterexamples=counter,
            tasks=sorted({e["task"] for e in es}),
            repos=sorted({e["repo"] for e in es}),
            outcome_counts={
                k: dict(Counter(str(e["actual"][k]) for e in es))
                for k in ("formed", "adopted", "verified")
            },
            effect="unknown",
            maturity="multi_task_hypothesis"
            if len({e["task"] for e in es}) >= 2
            else "single_task_hypothesis",
        )
    return out, edges


def bind(state, choice):
    if choice == "KEEP":
        return dict(choice=choice, operations=[], base=state["organization_graph"]["version"])
    menu = state["candidates"]
    if choice not in menu:
        raise ValueError("Not in current native menu")
    c = menu[choice]
    ops = c["operations"]
    vector(ops)
    if c["base_version"] != state["organization_graph"]["version"] or c["target_version"] != c[
        "base_version"
    ] + len(ops):
        raise ValueError("Stale transition")
    return dict(
        choice=choice,
        operations=ops,
        base=c["base_version"],
        target=c["target_version"],
        menu=identity(menu),
        native_recheck_required=True,
    )


def compose(state, first, second):
    if first == second:
        return bind(state, first)
    if "KEEP" in (first, second):
        raise ValueError("KEEP and a change are alternatives")
    a = bind(state, first)["operations"]
    b = bind(state, second)["operations"]
    for key, c in state["candidates"].items():
        if c["operations"] == a + b:
            return bind(state, key)
    raise ValueError(
        "The complete ordered combination lacks native authorization; present alternatives separately"
    )


def retrieve(index, state, arm, *, exclude_repo=None):
    if arm == "R0":
        return []
    query = projection(state)
    tags = set(query["tags"])
    dims = set(query["dimensions"])
    cases = index["episodes"]
    bank = index["patterns"]
    results = []
    for choice in ["KEEP", *state["candidates"]]:
        bound = bind(state, choice)
        ops = bound["operations"]
        shape = ordered_shape(ops)
        f = family(ops)
        if exclude_repo is not None:
            eligible = {
                k: e
                for k, e in cases.items()
                if e["repo"] != exclude_repo and e["stage"] == "response"
            }
        else:
            eligible = {k: e for k, e in cases.items() if e["stage"] == "response"}
        variants = []
        for pid, p in bank.items():
            if p["stage"] != "response":
                continue
            refs = [k for k in p["sources"] if k in eligible]
            if not refs:
                continue
            hist = tuple(tuple(v) for v in p["shape"])
            dims_p = {d for d, v in p["dimensions"].items() if v["changed"]}
            adapted = (
                arm == "R3"
                and hist
                and hist[0][1] == "JOIN"
                and hist[1:] == shape
                and any(x[1] == "ROLE" for x in shape)
                and all(o.get("member") in state["organization_graph"]["members"] for o in ops)
            )
            if hist != shape and not adapted:
                continue
            for k in refs:
                e = eligible[k]
                history = set(e["state"]["tags"])
                overlap = tags & history
                state_fit = len(overlap) / max(1, len(tags | history))
                if arm == "R1":
                    if not overlap:
                        continue
                    score = state_fit
                else:
                    fit = len(dims & dims_p) / max(1, len(dims | dims_p))
                    if (f == "retain" and f not in tags) or (f != "retain" and not dims & dims_p):
                        continue
                    score = state_fit + fit + int(f in tags)
                    if arm == "R3":
                        # Evidence and conditions must survive exclusion of the query repository.
                        if len({eligible[i]["task"] for i in refs}) < 2 or f not in tags:
                            continue
                        if p["context"] not in tags and p["context"] != "no_specific_signal":
                            continue
                        witnessed = sum(eligible[i]["actual"]["verified"] is True for i in refs)
                        contradicted = sum(eligible[i]["actual"]["formed"] is False for i in refs)
                        score += 0.5 * state_fit + 0.25 * (witnessed - contradicted) / len(refs)
                variants.append((score, pid, k, len(refs)))
        if variants:
            score, pid, k, n = max(variants, key=lambda x: (x[0], x[1], x[2]))
            results.append(
                dict(
                    choice=choice,
                    family=f,
                    case=k,
                    pattern=pid if arm == "R3" else None,
                    score=score,
                    eligible_sources=n,
                    base=bound["base"],
                    operations=ops,
                    source_dimensions=vector(ops),
                )
            )
    return sorted(results, key=lambda r: (-r["score"], r["choice"]))[:2]


def bind_live(world, runtime, state, choice, *, native_evidence):
    """A retrieval hit is advisory; the normal native permission and budget checks still apply."""
    from . import software_assignment_policy as policy
    from . import software_organization_patch_v262 as controller

    fresh = policy.public_state(world, runtime, native_evidence, state["condition"])
    if (
        fresh["organization_graph"] != state["organization_graph"]
        or fresh["resources"] != state["resources"]
    ):
        raise ValueError("Organization or resources changed after retrieval")
    original = bind(state, choice)
    if choice != "KEEP":
        live = fresh["candidates"].get(choice)
        if not live or live != state["candidates"][choice]:
            raise ValueError("Organization choice changed before activation")
        controller.validate(world, runtime, state["condition"], live)
    return dict(original, native_validated=True)
