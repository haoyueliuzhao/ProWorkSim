"""A public coordination record alongside the existing versioned organization controller."""

from copy import deepcopy
from types import SimpleNamespace
import json

from . import software_fixed_pair_v307 as pair
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function
from .software_organization_patch_v247 import snapshot

DIAGNOSE = (
    "Investigate the assigned uncertainty from the issue and accessible source. Find an alternative "
    "mechanism or an uncovered path that would change the owner's next action. Prefer a different "
    "entry, input or downstream effect to duplicating the owner's current work. Share a reproducible "
    "finding with the entry point, input, version, expected and observed behavior. If only a "
    "hypothesis is available, label it. Switch to joint work when an actionable distinction appears."
)
VERIFY = (
    "Check the assigned public behavior on the exact accessible candidate. Choose a discriminating "
    "input and an ordinary regression control. Report version, selection, expected and observed "
    "results, including failures. If only the baseline is accessible, say so and request the "
    "published patch or send a runnable check to the owner. Patch IDs are not evidence IDs. "
    "A local pass covers only the exercised behavior."
)
CONFIRM = (
    "Check one assumption against an independent public source if useful. Send the version and "
    "observation, then yield unless a distinct risk remains. Avoid building a duplicate fixture."
)
SHARE = (
    "Compare with available evidence. When feasible establish your own observation before sharing "
    "speculation. Relay a blocker, contradiction or usable product promptly. Do not wait for approval. "
    "Distinguish a claim, a receipt, integration and validation. If an independent test disappears "
    "or a version changes, state which evidence is now missing."
)
COORDINATE = (
    "Coordinate the team, not the code. Compare public observations by producer, actual source, "
    "selection and result. A report is a claim until independently checked. Reference evidence IDs "
    "from trigger.coordination in assessment.event or comparison, and cite trigger in assessment.evidence. "
    "What is covered, what conflicts, and which evidence adds information? Is the gap solvable under the "
    "current assignments? Decide whether to continue independent work, exchange evidence now, verify, "
    "integrate, or stop repeating work. In current_path.next_action give the named worker a concrete "
    "next action, evidence to exchange, recipient and stopping condition. KEEP can guide without changing "
    "the graph. ABSTAIN when information is insufficient. Change only for an available distinct product "
    "and a feasible first step on the actual source. Check test_access and first_steps together. If the "
    "worker cannot see the candidate, arrange publication or a runnable check, not a fictitious rerun. "
    "Use D5 verification across roles. Do not introduce a dependency just to get a second opinion. "
    "Use reevaluate for the next observable result. No extra fields or prose."
)


def role_text(graph, actor, jobs):
    duties = []
    for name, job in jobs.items():
        roles = set(job["duties"])
        if "owner" in roles:
            mode = graph["work"][name].get("expected_product", "").partition(":")[0]
            duties.append(
                {"diagnosis": DIAGNOSE, "verification": VERIFY, "confirmation": CONFIRM}.get(
                    mode, pair.BUILD
                )
            )
        if roles & {"review", "verify", "independent_test_designer", "regression_auditor"}:
            duties.append(VERIFY)
        if roles & {"diagnose", "requirement_challenger", "entrypoint_reviewer"}:
            duties.append(DIAGNOSE)
        if roles & {"integration", "integrate", "receive", "handoff"}:
            duties.append(
                "Check who needs the product, its exact source and what is still missing before integrating."
            )
    if actor == pair.v306.shared.SIGNER:
        duties.append(
            "You sign the integrated tree. Compare outstanding contrary evidence with the version to submit."
        )
    if not duties:
        duties.append("Convey outstanding results and yield when your useful work is complete.")
    return (
        f"Active duties for {actor}, graph v{graph['version']}. "
        + compact(jobs)
        + " "
        + " ".join(dict.fromkeys(duties))
        + " "
        + SHARE
    )


def workflow(arm):
    if arm not in {"A", "B", "C"}:
        raise ValueError(arm)
    base = pair.v306.shared
    render = clone_function(pair.render, {**vars(pair), "role_text": role_text})

    def view(raw, actor, role, version, history, world, runtime):
        shown, meta = base.worker_view(raw, actor, role, version, history, world, runtime)
        graph = snapshot(world)
        shown = deepcopy(shown)
        render(
            shown,
            graph,
            actor,
            role,
            "A" if arm == "A" else "D",
            runtime.team_budget.snapshot()["available_tokens"],
            world.org_current_identity(actor)["source_reference"],
        )
        for item in meta.get("snapshots", []):
            i = item["index"]
            meta["items"][i]["shown_hash"] = identity(shown["messages"][i])
        meta.update(
            shown_wire=identity(shown),
            active_role_version=graph["version"],
            role_specific=arm != "A",
            conditioned_context=arm != "A",
        )
        return shown, meta

    class Execution(base.Execution):
        __init__ = clone_function(
            base.Execution.__init__, {**base.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(**{**vars(base), "Execution": Execution})


def evidence(outcome, step, findings):
    """Never infer adoption from views, or turn a worker's natural-language claim into a receipt."""
    d = outcome.get("decision") or {}
    reply = outcome.get("response") or {}
    r = reply.get("result") or {}
    if not reply.get("ok") or not isinstance(r, dict):
        return None
    op = d.get("action")
    args = d.get("arguments") or {}
    actor = outcome.get("worker_id")
    ref = r.get("source_reference")
    record = dict(
        id=f"E{step}",
        producer=actor,
        step=step,
        source=ref,
        tool=op,
        behavior=None,
        expected=None,
        observed=None,
        hypothesis=None,
        recipient=None,
        visibility="unknown",
        adoption="unknown",
        validation="unknown",
    )
    if op in ("run_tests", "run_patch_review_tests") and r.get("executed") and ref:
        selected = (r.get("selection_normalization") or {}).get("executed") or args.get("selection")
        record.update(
            kind="test",
            behavior=selected,
            observed=dict(passed=r.get("passed"), counts=r.get("counts")),
            report=r.get("report_id"),
            validation="execution only",
        )
    elif op == "send_message":
        seq = r.get("message_sequence")
        finding = findings.get(str(seq)) if seq else None
        if not finding or finding.get("sender") != actor:
            return None
        record.update(
            kind="claim",
            source=finding.get("sender_version"),
            message=seq,
            recipient=finding.get("recipient"),
            behavior=finding.get("task"),
            hypothesis=(finding.get("claim") or " ".join(finding.get("excerpts") or []))[:640],
            visibility="addressed, presentation unconfirmed",
        )
    elif op == "integrate_patch" and ref:
        record.update(
            kind="integration",
            patch=r.get("patch_id") or args.get("patch_id"),
            observed=(r.get("paths") or [])[:8],
            adoption="merged only",
        )
    elif op in {"handoff_patch", "fix_patch", "complete_evidence", "adopt_evidence"}:
        if op == "handoff_patch" and not r.get("handoff_sequence"):
            return None
        record.update(
            kind="product",
            patch=r.get("patch_id") or args.get("patch_id"),
            recipient=r.get("recipient"),
            observed=r.get("evidence_id") or args.get("evidence_id") or r.get("handoff_sequence"),
        )
    else:
        return None
    return record


class Journal:
    def __init__(self):
        self.recent = []
        self.seen = set()
        self.first_peer = False

    def push(self, item):
        if not item:
            return None
        fingerprint = identity(
            {k: v for k, v in item.items() if k not in {"id", "step", "report", "message"}}
        )
        if fingerprint in self.seen:
            return None
        self.seen.add(fingerprint)
        self.recent.append(item)
        first = (
            not self.first_peer
            and item["producer"] != "member_001"
            and item["kind"] in ("test", "claim", "product")
        )
        self.first_peer |= first
        if (
            first
            or item["kind"] in ("test", "integration", "claim")
            or item["tool"] in ("handoff_patch", "complete_evidence")
        ):
            return dict(
                type="verification" if item["kind"] == "test" else "coordination",
                member=item["producer"],
                step=item["step"],
                id=identity([item["id"], fingerprint]),
                reason="first peer evidence" if first else "new public " + item["kind"],
            )
        return None

    def packet(self):
        records = deepcopy(self.recent[-5:])
        return dict(
            latest=records,
            scope="Compare only same source and selection. Missing values remain unknown.",
        )


def coordinate(parent, append, graph):
    checks = {x["id"]: x["verify_behavior"] for x in graph["packages"]}

    class Observer(parent):
        def attach(self, *args):
            super().attach(*args)
            self.journal = Journal()
            self.log = self.native_out / "coordination.jsonl"

        def observe(self, outcome, facts):
            visible = super().observe(outcome, facts) or {}
            step = self.rt.opportunities
            item = evidence(outcome, step, self.w.audit_state().get("peer_findings", {}))
            if item:
                who = item["producer"]
                task = (outcome.get("decision") or {}).get("arguments") or {}
                package = task.get("task_id") or self.w.dynamic()["active_work"].get(who)
                if isinstance(package, str) and package in checks:
                    item["expected"] = {"opening_check": checks[package], "package": package}
            extra = self.journal.push(item)
            if item:
                append(self.log, dict(event="observation", item=item, eligible=bool(extra)))
            if self.mode == "K" or self.w.protocol()["terminal"]:
                return visible
            if extra and not visible:
                visible = self.fold(extra)
            if visible:
                trigger = (
                    visible.get("trigger")
                    or extra
                    or dict(
                        type="coordination",
                        step=step,
                        member=outcome.get("worker_id"),
                        id=identity([step, visible.get("event_id")]),
                    )
                )
                # Only public, version-checked dispositions may upgrade a claim.
                packet = self.journal.packet()
                final = self.w.org_current_identity("member_001")["source_reference"]
                for row in packet["latest"]:
                    if row["kind"] == "test":
                        row["same_signer_source"] = row["source"] == final
                    if row["kind"] == "claim":
                        history = (
                            self.w.audit_state()
                            .get("peer_findings", {})
                            .get(str(row["message"]), {})
                        )
                        row["adoption"] = history.get("resolution") or "unconfirmed"
                        row["finding_status"] = history.get("status", "unknown")
                visible["trigger"] = {**trigger, "coordination": packet}
                append(
                    self.log,
                    dict(
                        event="opportunity",
                        step=step,
                        trigger=trigger.get("type"),
                        reason=(extra or trigger).get("reason"),
                        ids=[x["id"] for x in self.journal.recent[-5:]],
                    ),
                )
            return visible

        def feedback(self, facts, rec, proposal):
            super().feedback(facts, rec, proposal)
            append(
                self.log,
                dict(
                    event="decision",
                    step=self.rt.opportunities,
                    status=rec.get("status"),
                    choice=proposal.get("choice"),
                    next_action=proposal.get("current_path"),
                    product=proposal.get("product"),
                    ops=rec.get("completed", []),
                    reevaluate=proposal.get("reevaluate"),
                ),
            )

    return Observer


def amend(wire, state):
    msg = wire["messages"][0]
    msg["content"] = (
        msg["content"].replace(
            "Prefer KEEP if the current owner can run the same discriminating check.", ""
        )
        + "\n"
        + COORDINATE
    )
    # The controller owns fields, offered source/tool pairs and version expansion.
    body = json.loads(wire["messages"][-1]["content"])
    trigger = state["project_graph"].get("trigger") or {}
    body["project"]["trigger"] = trigger
    wire["messages"][-1]["content"] = compact(body)
    return wire
