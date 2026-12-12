"""Render only the active member's instructions and authorized context on top of T1."""

from copy import deepcopy
import json
from types import SimpleNamespace
from . import software_finish_v302 as shared
from . import software_single_v303 as single
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function
from .software_organization_patch_v247 import snapshot

SOLO = (
    "You alone locate, implement, check and submit the public issue. Use begin_work on work_root "
    "when needed. Check observable behavior and regressions on the current version. "
    "Use submit_integration({}) to finish the current tree when justified. No package closure, "
    "test result or publication is a submission prerequisite."
)
SUMMARY = (
    "Summarize only supported work for the current assignment. Preserve source and version. "
    "Include relevant OWN_FINDINGS, PEER_FINDINGS, OPEN_HYPOTHESES, REFUTED_HYPOTHESES, "
    "COVERAGE_GAPS and NEXT_WORK where supported. Attribute claims and keep counterexamples. "
    "A decision or a peer claim is not a test result. Do not infer private reasoning."
)
CHECK = (
    "Derive expected behavior independently from the issue and public interfaces. Try a "
    "boundary or counterexample that distinguishes plausible explanations. Check an accessible "
    "candidate and identify its version. Send reproducible evidence or the actual coverage to the owner."
)
DUTIES = {
    "owner": "Produce the assigned work. For code, trace the entry point and preserve public behavior. "
    "For a test or diagnostic, produce a reproducible check with a public basis. Publish needed changes.",
    "integration": "Check version, dependency order and conflicts before using contributions. Verify the integrated behavior.",
    "review": CHECK,
    "regression_auditor": CHECK,
    "independent_test_designer": CHECK,
    "diagnose": "Use a separate source of evidence to discriminate between explanations. Return a reproducible diagnosis.",
    "entrypoint_reviewer": "Follow the public user entry end to end and check what actually reaches the implementation.",
    "requirement_challenger": "Compare competing interpretations against the public requirement and look for a counterexample.",
    "receive": "Check the delivered version and decide whether to use it. Report unresolved blockers.",
    "handoff": "Identify the producer, usable product, recipient and next action. Send any blocking evidence promptly.",
}
CLOSE = "Current candidate can be submitted directly by member_001. Package completion, review and test status are advisory."
STATUS = (
    "Use OBSERVED for receipts only, ARTIFACT for versioned products, DECISION for assignments, "
    "HYPOTHESIS for unconfirmed technical claims, UNKNOWN for gaps and REFUTED for contradicted claims. "
    "Communicate immediately about blockers, interfaces, conflicts and ready products."
)


def deduplicate(issue):
    """Remove only a verbatim adjacent copy of a long issue prefix including its title."""
    title = issue.partition("\n")[0]
    index = issue.find(title + "\n", 1)
    if index >= 512 and issue.startswith(issue[:index], index):
        return issue[index:]
    return issue


def assignments(graph, actor):
    jobs = {}
    for key, work in graph["work"].items():
        if work["children"] or work["completed"]:
            continue
        duties = []
        if work["owner"] == actor:
            duties.append("owner")
        if work.get("reviewer") == actor:
            duties.append("review")
        if work.get("product_recipient") == actor and work["owner"] != actor:
            duties.append("receive")
        for task, member, role in graph["roles"].values():
            if task == key and member == actor:
                duties.append("integration" if role == "integrate" else role)
        if duties:
            jobs[key] = dict(
                duties=sorted(set(duties)),
                owner=work["owner"],
                scope=work.get("requirement_refs") or work["scope"],
                recipient=work.get("product_recipient"),
                files=work.get("file_scope", []),
                dependencies=work["dependencies"],
            )
    return jobs


def role_prompt(graph, actor, jobs):
    actions = list(
        dict.fromkeys(
            DUTIES.get(d, "Follow the current assigned duty within the permitted scope.")
            for job in jobs.values()
            for d in job["duties"]
        )
    )
    if not actions and actor != shared.SIGNER:
        actions.append(
            "Independently check a public behavior the owner may have missed, if useful. Share evidence or yield."
        )
    if actor == shared.SIGNER:
        actions.append(
            "You own final delivery. Integrate desired changes and use submit_integration({}) when ready."
        )
    return (
        f"Active duties for {actor}, graph v{graph['version']}. Supersede earlier assignments. "
        + compact(jobs)
        + " "
        + " ".join(actions)
    )


def structure(value, actor, early, solo):
    """Project planner annotations only. Never delay worker messages, tools or actual evidence."""
    if isinstance(value, list):
        return [structure(v, actor, early, solo) for v in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, v in value.items():
        if key in ("delivery_obligations", "submission_window") or (
            key == "closure" and isinstance(v, dict) and "required_for_delivery" in v
        ):
            continue
        if solo and key in (
            "work_authority",
            "current_file_authority",
            "organization_protocol",
            "actor_delivery_checklist",
            "fixed_organization",
            "organization_decision",
        ):
            continue
        if key in ("contract", "role_task") and isinstance(v, str):
            v = deduplicate(v)
        if key == "dynamic_contract" and solo:
            v = SOLO
        if key == "role_task" and solo:
            _, sep, task = v.partition("\n\n")
            if sep and v.startswith("The active organization"):
                v = SOLO + sep + task
        if key == "role_task" and isinstance(v, str):
            prefix, sep, body = v.partition("\n\n")
            if sep:
                v = prefix + sep + deduplicate(body)
        if (
            early
            and key in ("expected_product", "product", "check", "verify_behavior")
            and isinstance(v, str)
        ):
            # Actionable scope, requirements, roles, dependency and version references remain visible.
            v = "Planner interpretation deferred during initial inspection. Use public requirements and dynamic_status for detail."
        if key in (
            "messages",
            "handoffs",
            "peer_findings",
            "new_addressed_evidence",
            "public_requirements",
        ):
            result[key] = v
        else:
            result[key] = structure(v, actor, early, solo)
    return result


def render(wire, graph, actor, role, *, prompt, context, solo, early, remaining, version):
    jobs = assignments(graph, actor)
    messages = wire["messages"]
    if role == "condenser":
        if context or solo:
            instructions = (
                SUMMARY
                if not solo
                else "Preserve own test results, sources, versions, unresolved hypotheses, counterexamples and next work."
            )
            messages[0]["content"] = (
                instructions + " Current work: " + compact(jobs) + "\n" + messages[0]["content"]
            )
        return
    if role != "worker":
        return
    if solo:
        system = messages[0]["content"].split("Current team contract:", 1)[0]
        system = system.replace(" or assume private colleague memories are shared", "")
        messages[0]["content"] = system + SOLO
    elif prompt:
        messages[0]["content"] += "\n" + role_prompt(graph, actor, jobs)
    for m in messages:
        s = m.get("content")
        if m["role"] != "user" or not isinstance(s, str):
            continue
        if solo and s.startswith(("Initial active team size", "You are the sole worker")):
            m["content"] = "Begin the public task." if s.startswith("Initial") else SOLO
            continue
        if not s.startswith("{"):
            continue
        try:
            d = json.loads(s)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if not set(d).intersection(
            {
                "role_task",
                "observation",
                "observation_delta",
                "own_packages",
                "work_authority",
                "delivery_obligations",
                "submission_window",
            }
        ):
            continue
        if "delivery_obligations" in d or "submission_window" in d:
            d["finish_rule"] = SOLO if solo else CLOSE
        if (
            (context or solo)
            and "own_packages" in d
            and d.get("organization_version") != graph["version"]
        ):
            d = {
                "historical_opening_version": d.get("organization_version"),
                "public_requirements": d.get("public_requirements"),
            }
        m["content"] = compact(structure(d, actor, early and context, solo))
    if context:
        card = dict(
            public_facts="Public issue and repository baseline in the task. Only executed checks support observed results.",
            local=dict(
                member=actor,
                source=version,
                work=jobs,
                history="Your own observations and tool receipts",
            ),
            collaboration=dict(
                channels=[x for x in graph["collaboration"] if actor in x],
                early_independent_inspection=early,
                peer_claims="Check against receipts. Addressed messages and artifacts are available immediately.",
            ),
            organization=dict(
                version=graph["version"],
                members=graph["members"],
                priority=graph["priority"],
                remaining_team_tokens=remaining,
                signer=shared.SIGNER,
            ),
        )
        messages.append(dict(role="user", content=STATUS + "\n" + compact(card)))


def workflow(base, arm):
    solo = arm == "S"
    context = arm in ("C", "D", "K+", "F0+")
    prompt = arm in ("B", "D", "K+", "F0+")
    parent = single if solo else base

    def view(raw, actor, role, version, history, world, runtime):
        shown, meta = parent.worker_view(raw, actor, role, version, history, world, runtime)
        graph = snapshot(world)
        early = runtime.roles[actor]["opportunities"] <= 2 and not any(
            e.get("kind") in ("work_message", "handoff", "submit", "test", "fix_patch", "integrate")
            for e in world.state["software_events"][-24:]
        )
        # Only the mutable projected wire may change. The SDK owns the source messages.
        shown = deepcopy(shown)
        render(
            shown,
            graph,
            actor,
            role,
            prompt=prompt,
            context=context,
            solo=solo,
            early=early,
            remaining=runtime.team_budget.snapshot()["available_tokens"],
            version=world.org_current_identity(actor)["source_reference"],
        )
        for item in meta.get("snapshots", []):
            idx = item["index"]
            meta["items"][idx]["shown_hash"] = identity(shown["messages"][idx])
        meta.update(
            shown_wire=identity(shown),
            active_role_version=graph["version"],
            independent_window=early and context,
            role_specific=prompt,
            conditioned_context=context,
        )
        return shown, meta

    class Execution(parent.Execution):
        __init__ = clone_function(
            parent.Execution.__init__,
            {**parent.Execution.__init__.__globals__, "worker_view": view},
        )

    return SimpleNamespace(**{**vars(parent), "Execution": Execution})
