"""Fixed-pair factorial. Factor P changes only the system message, C only user views."""

from copy import deepcopy
import json
from types import SimpleNamespace

from . import software_role_context_v306 as v306
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function
from .software_organization_patch_v247 import snapshot

COMMON = (
    "Work on your assigned product within the public issue. Distinguish facts from hypotheses. "
    "Only a real test receipt shows execution, and only for its specified source and selection. "
    "Use the supplied public test entry. Share blockers and usable evidence promptly. "
    "The signer may submit the current tree directly with submit_integration({}). "
    "Review, publication, passing tests and package closure are not gates to submission."
)
BUILD = (
    "Trace the user entry and preserve the ordinary path as well as the reported edge case. "
    "Use the simplest viable repair. Before duplicating a peer's check, compare the input, "
    "expected behavior and source version. Integrate useful work and check the actual candidate. "
    "Decide whether remaining evidence would change the fix before spending more turns."
)
PROBE = (
    "Independently derive one uncertain behavior or competing explanation from the issue and source. "
    "Send the owner a concise, falsifiable observation early: relevant entry, source version, "
    "expected versus observed behavior and what would change the conclusion. Agreement is useful "
    "when independently supported. Prefer a small public check over maintaining a second fixture "
    "for the same behavior. If the exact candidate is inaccessible, identify that gap and request "
    "publication or send the owner a runnable check. Yield when no distinct work remains."
)
CONTEXT = (
    "Independent evidence view. Start from the public issue. Use the local record to distinguish "
    "your observations from peer claims. Consult the linked messages for detail. A claim is not "
    "confirmed by being repeated, and an offered patch need not be in the signed tree."
)
SUMMARY = (
    "Separate own evidence, peer evidence, competing explanations and unresolved behavior. "
    "Keep versions, contradictions, whether findings arrived before a change, and actual incorporation. "
    "Do not credit ideas from a later message as the origin of an earlier edit."
)


def parse(message):
    text = message.get("content")
    if isinstance(text, str) and text.startswith("{"):
        try:
            x = json.loads(text)
            if isinstance(x, dict):
                return x
        except ValueError:
            pass
    return {}


def role_text(graph, actor, jobs):
    duties = []
    for name, job in jobs.items():
        if "owner" in job["duties"]:
            duties.append(BUILD if name == "implementation" else PROBE)
        if "receive" in job["duties"]:
            duties.append(
                "Check what the peer actually established and whether it changes your plan."
            )
    if actor == v306.shared.SIGNER:
        duties.append(
            "You sign the final integrated candidate. Check changed paths before submitting."
        )
    if not duties:
        duties.append("No open independent assignment. Share any outstanding result, then yield.")
    return (
        f"Active duties for {actor}, graph v{graph['version']}. "
        + compact(jobs)
        + " "
        + " ".join(duties)
    )


def evidence(messages, actor, version):
    # Read only this actor's already-authorized SDK messages. Never inspect a peer's private log.
    peer = {}
    local = []
    for m in messages:
        if m["role"] not in ("user", "tool"):
            continue
        d = parse(m)
        if m["role"] == "tool":
            r = d.get("result")
            if not isinstance(r, dict) or not d.get("ok"):
                continue
            src = r.get("source_reference")
            if not src:
                continue
            if r.get("report_id") and r.get("executed"):
                local.append(
                    dict(
                        report=r["report_id"],
                        passed=r.get("passed"),
                        source=src,
                        on_own_current_version=src == version,
                    )
                )
            elif r.get("operation") and r.get("paths"):
                local.append(dict(operation=r["operation"], paths=r["paths"][:3], source=src))
            elif "matches" in r or "path" in r:
                local.append(dict(lookup=r.get("path", "search"), source=src))
            continue
        delta = d.get("observation_delta") or {}
        for view in (
            d,
            d.get("observation"),
            delta.get("changed") if isinstance(delta, dict) else None,
        ):
            if not isinstance(view, dict):
                continue
            for item in view.get("messages") or []:
                if (
                    not isinstance(item, dict)
                    or item.get("recipient") != actor
                    or item.get("actor_id") == actor
                ):
                    continue
                seq = item.get("sequence")
                if isinstance(seq, int):
                    peer[seq] = dict(
                        sequence=seq,
                        sender=item.get("actor_id"),
                        package=item.get("task_id"),
                        reference=item.get("fixed_reference"),
                    )
    return local[-3:], [peer[s] for s in sorted(peer)[-3:]]


def render(wire, graph, actor, kind, arm, remaining, source):
    prompt = arm in ("B", "D")
    context = arm in ("C", "D")
    jobs = v306.assignments(graph, actor)
    v306.render(
        wire,
        graph,
        actor,
        kind,
        prompt=False,
        context=False,
        solo=False,
        early=False,
        remaining=remaining,
        version=source,
    )
    msgs = wire["messages"]
    if kind == "condenser":
        if context:
            msgs[0]["content"] = (
                SUMMARY + " Current assignment: " + compact(jobs) + "\n" + msgs[0]["content"]
            )
        return
    if kind != "worker":
        return
    for m in msgs:
        if m["role"] != "user":
            continue
        d = parse(m)
        if not isinstance(d.get("own_packages"), list):
            continue
        for job in d["own_packages"]:
            if job.get("id") == "public_check":
                job["duties"] = [
                    "provide a reproducible observation" if x == "implement" else x
                    for x in job.get("duties", [])
                ]
        m["content"] = compact(d)
    msgs[0]["content"] += "\n" + COMMON
    if prompt:
        msgs[0]["content"] += "\n" + role_text(graph, actor, jobs)
    if context:
        local, peer = evidence(msgs, actor, source)
        card = dict(
            public_facts="Issue, baseline, public entry and requirement references above.",
            local=dict(actor=actor, source=source, work=jobs, recent_visible_evidence=local),
            collaboration=dict(
                visible_peer_messages=peer,
                channels=[x for x in graph["collaboration"] if actor in x],
            ),
            organization=dict(
                version=graph["version"],
                priority=graph["priority"],
                signer=v306.shared.SIGNER,
                remaining_tokens=remaining,
            ),
        )
        msgs.append(dict(role="user", content=CONTEXT + "\n" + compact(card)))


def workflow(arm):
    if arm not in ("A", "B", "C", "D"):
        raise ValueError("Unknown v307 condition")
    base = v306.shared

    def view(raw, actor, role, version, history, world, runtime):
        shown, meta = base.worker_view(raw, actor, role, version, history, world, runtime)
        shown = deepcopy(shown)
        graph = snapshot(world)
        render(
            shown,
            graph,
            actor,
            role,
            arm,
            runtime.team_budget.snapshot()["available_tokens"],
            world.org_current_identity(actor)["source_reference"],
        )
        for entry in meta.get("snapshots", []):
            i = entry["index"]
            meta["items"][i]["shown_hash"] = identity(shown["messages"][i])
        meta.update(
            shown_wire=identity(shown),
            active_role_version=graph["version"],
            role_specific=arm in ("B", "D"),
            conditioned_context=arm in ("C", "D"),
        )
        return shown, meta

    class Execution(base.Execution):
        __init__ = clone_function(
            base.Execution.__init__, {**base.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(**{**vars(base), "Execution": Execution})
