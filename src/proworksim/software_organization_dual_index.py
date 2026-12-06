"""Read-only conditional organization experience. Policy and native activation stay separate."""

from collections import defaultdict
from . import software_organization_pattern_index as old
from .software_graph_execution_v230 import CALL_BOUND
from .software_organization_experience import identity


def relations(state):
    """Relate obligations to accountable people, actual channels, versions and open work."""
    project = state["project_graph"]
    org = state["organization_graph"]
    cv = project.get("candidate_validation") or {}
    trigger = project.get("trigger") or {}
    explicit = project.get("triggering_channel_message") or {}
    findings = []

    def add(kind, scope, receipt, impact, alternative, paths, strength):
        findings.append(
            dict(
                kind=kind,
                scope=scope,
                evidence=identity(receipt),
                paths=paths,
                step=trigger.get("step"),
                organization_version=org["version"],
                impact=impact,
                alternative=alternative,
                strength=strength,
            )
        )

    for r in project.get("channel_requests", []):
        rid = r.get("id")
        if not rid or r.get("status") != "pending" or r.get("tool") != "send_message":
            continue
        parties = [r.get("sender"), r.get("recipient")]
        if parties[0] == parties[1] or any(org["members"].get(m) != "live" for m in parties):
            continue
        for task in r.get("tasks", []):
            work = org["work"].get(task, {})
            if task not in state["obligation_graph"] or work.get("completed") is not False:
                continue
            wp = project.get("work_product_states", {}).get(task, {})
            if wp.get("state") != "BLOCKED" or not any(
                b.get("reason") == "ungranted_channel" and b.get("request") == rid
                for b in wp.get("open_blockers", [])
            ):
                continue
            match = explicit.get("request") == rid
            if match and (
                explicit.get("delivered") is True
                or [explicit.get("sender"), explicit.get("recipient")] != parties
                or task not in explicit.get("tasks", [])
            ):
                continue
            add(
                "collaboration",
                task,
                [r, wp, explicit if match else None],
                "A pending request and this package's open channel blocker share an identity.",
                "The incumbent may have another route. Check whether the recipient has the product.",
                ["channel_requests", "work_product_states", "organization_graph.work"],
                "undelivered_receipt"
                if match and explicit.get("delivered") is False
                else "pending_and_scoped_blocker",
            )
            # Scoped pending receipts can remain visible after the triggering action changes.
            findings[-1].update(request=rid, sender=parties[0], recipient=parties[1])
    for m in old.observe(state):
        k = m["kind"]
        classification = {
            "orphaned": "responsibility",
            "duplicate_ownership": "responsibility",
            "dependency": "dependency",
            "wrong_review_version": "verification_delivery",
            "contradictory_verification": "verification_delivery",
            "conflict": "integration",
        }.get(k)
        if k == "verification" and cv.get("patch_id") and cv.get("source_reference"):
            classification = "verification_delivery"
        if classification:
            add(
                classification,
                m["scope"],
                m["source_id"],
                m["fact"],
                m["alternative"],
                [m["path"]],
                "review_candidate",
            )
    for task, ob in state["obligation_graph"].items():
        w = org["work"].get(task)
        if not w or w.get("completed") or w.get("children"):
            continue
        if "owner" in w and w["owner"] is None and "owner" in ob and ob["owner"] is None:
            add(
                "responsibility",
                task,
                [w, ob],
                "An open leaf has no owner in either graph.",
                "Check whether a separate work package already covers this scope.",
                ["organization_graph.work", "obligation_graph"],
                "review_candidate",
            )
        deps = w.get("dependencies") or []
        listed = project.get("work_product_states", {}).get(task, {})
        blockers = listed.get("open_blockers", [])
        if (
            deps
            and all(org["work"].get(d, {}).get("completed") is True for d in deps)
            and listed.get("state") == "BLOCKED"
            and any(b.get("reason") == "dependency" and b.get("upstream") in deps for b in blockers)
        ):
            add(
                "dependency",
                task,
                [w, listed, [org["work"][d] for d in deps]],
                "The named completed prerequisite still blocks this downstream obligation.",
                "Check whether a newer upstream artifact invalidated completion.",
                ["organization_graph.work", "work_product_states"],
                "review_candidate",
            )
    axes = {
        "collaboration": ("D3", "D7"),
        "responsibility": ("D0", "D2"),
        "dependency": ("D2", "D4", "D7"),
        "verification_delivery": ("D5", "D6"),
        "integration": ("D2", "D6"),
    }
    for finding in findings:
        ds = axes[finding["kind"]]
        finding.update(
            dimensions=ds,
            project_node=identity(project),
            organization_node=identity(org),
            obligation_node=identity(state["obligation_graph"]),
            compatible_options=[
                k
                for k, c in state["candidates"].items()
                if any(op["dimension"] in ds for op in c["operations"])
            ],
            event_time=None,
            requires_impact_review=True,
        )
    return findings


def signature(state):
    org = state["organization_graph"]
    p = state["project_graph"]
    cv = p.get("candidate_validation") or {}
    work = org["work"]
    relations_seen = relations(state)
    public = set(old.projection(state)["tags"]) - set(old.FAMILIES)
    phase = (
        "integration"
        if cv.get("patch_id")
        else "implementation"
        if "authored_candidate" in public
        else "exploration"
    )
    active = [k for k, v in work.items() if not v.get("completed") and not v.get("children")]
    public.add("phase_" + phase)
    if p.get("peer_findings") or (p.get("decision_context") or {}).get("public_report_index"):
        public.add("public_peer_material")
    needs = {r["kind"] for r in relations_seen}
    if any(
        k in (p.get("owner_next_steps", {}).get(work[k].get("owner"), {}).get("writable") or [])
        and (
            k == (p.get("structural_facts") or {}).get("active_work", {}).get(work[k]["owner"])
            or work[k].get("authors")
            or cv.get("patch_id")
            and cv.get("target_member") == work[k]["owner"]
        )
        for k in active
    ):
        needs.add("owner_can_continue")
    if len(active) > 1:
        needs.add("parallel_packages")
    return dict(
        stage=phase,
        project=sorted(public),
        organization=sorted(needs),
        relations=relations_seen,
        open_leaves=active,
        resources=state["resources"],
        source_graphs=[identity(p), identity(state["obligation_graph"]), identity(org)],
    )


def overlap(a, b):
    a, b = set(a), set(b)
    return len(a & b) / max(1, len(a | b))


def operations_key(ops):
    return tuple(old.ordered_shape(ops))


def pattern_key(c):
    sig = c["signature"]
    return identity(
        [
            c["stage"],
            sig["stage"],
            sorted(sig["organization"]),
            operations_key(c["operations"]),
            c["expected"]["artifact"],
        ]
    )[:24]


def library(cases):
    """Rebuild supports, exclusions and postings after leave-repository-out filtering."""
    problem = defaultdict(set)
    transform = defaultdict(set)
    patterns = defaultdict(list)
    for c in cases:
        i = c["id"]
        for axis in ("project", "organization"):
            for fact in c["signature"][axis]:
                problem[(axis, fact)].add(i)
        transform[operations_key(c["operations"])].add(i)
        patterns[pattern_key(c)].append(c)
    return problem, transform, patterns


def evaluate_fit(state, sig, choice):
    ops = old.bind(state, choice)["operations"]
    fam = old.family(ops)
    needs = set(sig["organization"])
    facts = set(sig["project"])
    g = state["project_graph"]
    cv = g.get("candidate_validation") or {}
    if choice != "KEEP":
        candidate = state["candidates"][choice]
        budget = state["resources"]
        turns = len(candidate["reserved_worker_actions"]) + len(
            state["organization_graph"]["priority"]
        )
        if turns * CALL_BOUND > budget["available_tokens"] or turns > min(
            budget["remaining_attempts"], budget["remaining_decisions"]
        ):
            return "Inapplicable", "insufficient native reserved opportunities"
    if (
        fam == "validate"
        and cv.get("exact_final_test")
        and cv.get("source_reference")
        and cv["exact_final_test"].get("source_reference") == cv["source_reference"]
        and cv["exact_final_test"].get("passed") is True
        and cv.get("semantic_status") == "VERIFIED"
    ):
        return "Inapplicable", "equivalent behavior and target already verified"
    if fam == "retain" and "owner_can_continue" in needs and not sig["relations"]:
        return "Applicable", "incumbent has an open writable obligation"
    # Need and implementation are independent: a LINK must address the actual endpoints and package.
    if fam == "handoff" and "collaboration" in needs:
        for r in sig["relations"]:
            if r["kind"] != "collaboration":
                continue
            if any(
                op["operation"] == "LINK"
                and op.get("task") == r["scope"]
                and {op.get("member"), op.get("peer")} == {r["sender"], r["recipient"]}
                for op in ops
            ):
                return "Applicable", "legal link covers pending endpoints and blocked package"
    if (
        fam == "diagnosis"
        and "incident_receipt" in facts
        and "diagnosis" in [old.NEEDS.get(m["kind"], (None,))[0] for m in old.observe(state)]
    ):
        return "Applicable", "bound repeated failure and current diagnostic candidate"
    if fam == "validate" and "verification_delivery" in needs and cv.get("patch_id"):
        return "Applicable", "fixed target with scoped verification need"
    return (
        "Unknown",
        "may be proposed for inspection; evidence of an incremental product remains incomplete",
    )


def retrieve(cases, state, arm, repo, *, all_families=False):
    if arm not in ("R0", "R2", "R3"):
        raise ValueError("Use frozen R1 for case baseline")
    if arm == "R0":
        return []
    eligible = {c["id"]: c for c in cases if c["repo"] != repo and c["stage"] == "response"}
    problem, transform, groups = library(eligible.values())
    sig = signature(state)
    hits = set().union(
        *(
            problem.get((axis, fact), set())
            for axis in ("project", "organization")
            for fact in sig[axis]
        )
    )
    ranked = []
    for choice in ["KEEP", *state["candidates"]]:
        bound = old.bind(state, choice)
        shape = operations_key(bound["operations"])
        family = old.family(bound["operations"])
        status, reason = evaluate_fit(state, sig, choice)
        if status == "Inapplicable":
            continue
        alternatives = []
        for case_id in hits | transform.get(shape, set()):
            c = eligible[case_id]
            exact = operations_key(c["operations"]) == shape
            if not exact:
                # A fact match can surface a different historic route to the same work product.
                # Replace only auxiliary links/turns; never erase membership or ownership conditions.
                def core(seq):
                    return tuple(a for a in seq if a[1] not in ("LINK", "TURN"))

                native = state["candidates"].get(choice, {})
                if not (
                    case_id in hits
                    and core(shape)
                    and core(shape) == core(operations_key(c["operations"]))
                    and c["expected"]["artifact"]
                    and c["expected"]["artifact"] == native.get("artifact")
                    and c["family"] == family
                ):
                    continue
            group = groups[pattern_key(c)]
            features = c["signature"]
            state_score = (
                overlap(features["project"], sig["project"])
                + overlap(features["organization"], sig["organization"])
            ) / 2
            # All exact bindings share structure; shared axes with current evidence are an extra, soft cue.
            axes = {op["dimension"] for op in bound["operations"]}
            kind_axes = {
                "responsibility": {"D0", "D2"},
                "collaboration": {"D3", "D7"},
                "dependency": {"D2", "D4"},
                "verification_delivery": {"D5", "D6"},
                "integration": {"D6"},
            }
            observed_axes = set().union(*(kind_axes.get(k, set()) for k in sig["organization"]))
            dimension_score = (float(exact) + overlap(axes, observed_axes)) / 2
            evidence = c["actual"]
            outcome_score = (
                sum(evidence.get(k) is True for k in ("formed", "delivered", "adopted", "verified"))
                / 4
            )
            condition_score = 1 if status == "Applicable" else 0
            terms = dict(
                state=state_score,
                transformation=dimension_score,
                condition=condition_score,
                evidence=outcome_score,
            )
            score = sum(terms.values()) / 4
            if arm == "R3":
                # Patterns qualify or temper explanations without eliminating a lawful single-case backstop.
                nrepos = len({e["repo"] for e in group})
                neg = sum(
                    e["actual"].get("formed") is False or e["actual"].get("verified") is False
                    for e in group
                )
                score += (min(nrepos - 1, 2) / 2 - neg / len(group)) / 8
            alternatives.append((score, case_id, terms))
        if alternatives:
            score, k, terms = max(alternatives, key=lambda v: (v[0], v[1]))
            grp = groups[pattern_key(eligible[k])]
            ranked.append(
                dict(
                    choice=choice,
                    family=family,
                    source=k,
                    pattern=pattern_key(eligible[k])
                    if arm == "R3" and len({e["task"] for e in grp}) >= 2
                    else None,
                    mapping="exact"
                    if operations_key(eligible[k]["operations"]) == shape
                    else "same product, native auxiliaries",
                    applicability=status,
                    reason=reason,
                    score=score,
                    terms=terms,
                )
            )
    chosen = []
    for item in sorted(ranked, key=lambda h: (-h["score"], h["choice"])):
        if item["family"] not in {x["family"] for x in chosen}:
            chosen.append(item)
        if not all_families and len(chosen) == 2:
            break
    return chosen
