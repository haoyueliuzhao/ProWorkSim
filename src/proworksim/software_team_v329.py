"""Shared public evidence, organization planning and execution for v329–v333."""

from copy import deepcopy
import json
import re
from types import SimpleNamespace

from jsonschema import Draft202012Validator
from . import software_team_v328_3 as base
from . import software_team_v325 as controller
from . import software_team_v324 as handoff
from . import software_worker_feedback as feedback
from . import software_coding_surface as coding
from . import software_coding_catalog as catalog
from . import software_candidate_history as versions
from . import software_repair_cycle as repair
from . import software_coding_observation as observation
from . import software_product_flow as flow
from . import software_coding_policy as policy
from . import software_team_value_v311 as planning
from . import software_organization_context_v313 as context
from . import software_adaptive_opening as opening
from . import software_organization_patch_v247 as graph
from .software_context_builder_v230 import compact, identity

from .software_coding_world import POOL, World, annotate_receipt, statement as statement

A, B, C, D = POOL
SIGNER = A
mid = base.old.base.mid


class Fit(base.Fit):
    """Route an unindexed, delivered finding through the same material-change filter."""

    def __init__(self):
        super().__init__()
        self.pending_owners = policy.PendingOwners()

    def feedback(self, proposal, rec):
        super().feedback(proposal, rec)
        self.pending_owners.applied(rec)

    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        self.pending_owners.advance(graph, outcome.get("worker_id"), outcome)
        decision = outcome.get("decision") or {}
        args = decision.get("arguments") or {}
        reply = outcome.get("response") or {}
        sent = reply.get("result") or {}
        if (
            not observation
            and decision.get("action") == "send_message"
            and reply.get("ok")
            and isinstance(sent, dict)
            and sent.get("message_sequence")
            and args.get("recipient") in POOL
            and re.search(r"(?im)^\s*(Finding|Counterexample)\s*[:：]", args.get("body") or "")
        ):
            observation = dict(
                id=f"E{step}",
                step=step,
                kind="claim",
                producer=outcome["worker_id"],
                recipient=args["recipient"],
                message=sent["message_sequence"],
                tool="send_message",
                behavior=args.get("task_id"),
                hypothesis=args["body"][:640],
                validation="unverified",
            )
        item = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if item and self.pending_owners.waiting and not getattr(self, "closing", False):
            item["awaiting_first_turn"] = dict(self.pending_owners.waiting)
        return item


finalize_decision = base.finalize_decision
project_state = base.project_state
public_progress = base.public_progress
ROLES = {
    "requirement_challenger": "Independent public requirement and counterexample, with uncertainty",
    "independent_test_designer": "Discriminating check for an uncovered behavior",
    "entrypoint_reviewer": "Independent user-entry and downstream path evidence",
    "regression_auditor": "Compatibility or regression evidence",
    "integrate": "Integration and conflict assessment for a published product; 001 still signs",
}
AXES = {
    "O1": "Uncovered public obligation",
    "O2": "Missing capability or access",
    "O3": "Distinct information not yet available to its decision maker",
    "O4": "Handoff, integration or dependency mismatch",
    "O5": "Behavior unverified on the relevant version",
    "O6": "Capacity, scheduling, duplication or cost mismatch",
}
BUNDLES = {
    "capacity": "D0 D1 D2 D3 D7",
    "new_work_or_transfer": "D1 D2 D3 D7",
    "blocked_product": "D2 D3 D4 D6",
    "independent_check": "D1 D3 D5 D7",
    "conflict": "D1 D2 D3 D6 D7",
    "release": "D0 D1 D2 D7",
}
OPENING = (
    planning.prior.CORE.replace("Your explanation is\nfor offline audit only. ", "")
    + """
Compare a pair with teams of three and four under the same team budget. Choose the smallest
team that can deliver the needed distinct products. Extra seats are optional. Choose 002's
actual duty first. Only split implementation when R1 and R2 are separable. Otherwise both
anchors belong to the implementation owner. Select zero, one or two additional duties, each
with a different useful output, package and receiver. Weigh cost to exchange and integrate.
A quote may repeat another requirement. Do not manufacture extra work. First selects a starting
member. Each extra receives a turn and reports to the selected package owner. Output only the
offered fields. No technical directions."""
)
EXTRA_SCHEMA = planning.shared.obj(
    dict(role={"enum": list(ROLES)}, package={"enum": ["lead", "partner"]})
)
START_SCHEMA = planning.shared.obj(
    dict(
        duty={"enum": list(planning.DUTIES)},
        scope={"enum": ["R1", "R2", "both"]},
        first={"enum": [A, B]},
        additional=dict(type="array", maxItems=2, uniqueItems=True, items=EXTRA_SCHEMA),
    )
)


def start_wire(pk, spec):
    wire = planning.shared.request(
        OPENING,
        dict(
            project_state=dict(
                issue=pk["issue"], code=pk["code"], behaviors=spec, tests=[], known_regressions=[]
            ),
            work_obligations=pk["obligations"],
            organization_state=dict(
                starting=[A, B],
                signer=A,
                optional=[C, D],
                duty_for_002=planning.DUTIES,
                additional_products=ROLES,
                package="lead is 001's package and partner is 002's. Scope applies to 002. Only parallel implementation requires one anchor. Otherwise choose both for full delegation.",
            ),
            independent_evidence=[],
            resource_state=dict(
                team_tokens=pk["team_tokens"], minimum_per_extra=planning.CALL_BOUND
            ),
            mismatch_questions=AXES,
            combination_examples=BUNDLES,
        ),
        START_SCHEMA,
        "activate_organization",
    )
    wire["max_tokens"] = 4096
    return wire


def construct(pk, baseline, selection):
    Draft202012Validator(START_SCHEMA).validate(selection)
    duty = selection["duty"]
    scope = "both" if duty == "partner_implements" else selection["scope"]
    pair = context.construct(
        pk, baseline, dict(duty=duty, scope=scope, first=selection["first"], third="none")
    )
    if not selection["additional"]:
        return pair
    seed = dict(contract="v330-staffing", pair=pair, additional=selection["additional"])
    return expand(pk, seed)[0]


def expand(pk, seed):
    extra = seed["additional"]
    if not pk.get("candidate_member", {}).get("eligible") or not 1 <= len(extra) <= 2:
        raise ValueError("One or two funded extra products required")
    pair, ops = opening.compile_plan(pk, seed["pair"])
    if pair["members"] != [A, B] or len(pair["packages"]) != 2:
        raise ValueError("Expected the validated two-package core")
    plan = deepcopy(pair)
    plan.update(contract="v330-staffing", pair=seed["pair"], additional=extra, newcomer={})
    if len({x["role"] for x in extra}) != len(extra):
        raise ValueError("Duplicate additional role. Use a distinct product or fewer workers.")
    for member, item in zip((C, D), extra):
        Draft202012Validator(EXTRA_SCHEMA).validate(item)
        job = plan["packages"][int(item["package"] == "partner")]
        role = item["role"]
        if role == "integrate" and (job["owner"] == A or not job["scope"]):
            raise ValueError("Additional integration needs a delegated implementation")
        if role == "independent_test_designer" and job["product"].startswith("verification:"):
            raise ValueError("Already an assigned verification product")
        plan["members"].append(member)
        plan["schedule"].append(member)
        plan["newcomer"][member] = dict(
            distinct_work=ROLES[role],
            recipient=job["owner"],
            exit_condition="Product delivered or uncovered work withdrawn",
            reserved_tokens=planning.CALL_BOUND,
        )
        job["support"].append(dict(member=member, role=role))
        ops.extend(
            [
                graph.op("JOIN", member=member),
                graph.op(
                    "INTEGRATE" if role == "integrate" else "ROLE",
                    member=member,
                    task=job["id"],
                    role=role,
                ),
                graph.op("LINK", member=member, peer=job["owner"], task=job["id"]),
                graph.op("TURN", member=member),
            ]
        )
    if (len(plan["schedule"]) + 1) * planning.CALL_BOUND > pk["team_tokens"]:
        raise ValueError("Reserve the scheduled actions and a signer opportunity")
    return plan, ops


def compile_staffing(pk, offered):
    plan, ops = expand(pk, offered)
    if plan != offered:
        raise ValueError("Opening duties or recipients changed after compilation")
    return plan, ops


class WorkerWorld(base.World):
    def _tool_definitions(self, project_id):
        return feedback.read_schema(super()._tool_definitions(project_id))

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if project_id != base.PROJECT or tool != "read_file":
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        page = super()._tool_project_action(
            actor, project_id, tool, feedback.page_request(arguments), interface_profile
        )
        return feedback.page_notice(arguments, page)

    def test_receipt(self, event, patch_id=None, report=None):
        row = super().test_receipt(event, patch_id, report)
        return annotate_receipt(self, event, report, row)


def independent(audit, patches, included):
    findings = deepcopy(audit.get("organization_findings", [])[-8:])
    for f in findings:
        f["overlap"] = [
            g["sequence"]
            for g in findings
            if g["producer"] != f["producer"]
            and g["sequence"] < f["sequence"]
            and g["hypothesis"].casefold().split() == f["hypothesis"].casefold().split()
        ]
        f["adoption"] = "unknown"
    return dict(
        findings=findings,
        meaning="Overlap is exact excerpt matching only. No prior signal does not prove independent reasoning. Check implications against public receipts. A claim is not an order.",
        products=[
            dict(
                id=k,
                producer=p["author"],
                source=p["source_reference"],
                packages=sorted(p["task_snapshots"]),
                state="included_by_signer" if k in included else "published_only",
            )
            for k, p in list(patches.items())[-8:]
        ],
    )


def decision_state(state, public, audit, products, exposure):
    graph = state["organization_graph"]
    checks = []
    for t in sorted(audit["tests"].values(), key=lambda t: t["test_sequence"])[-8:]:
        checks.append(
            dict(
                evidence=policy.test_fact(t),
                id=t["test_sequence"],
                actor=t["worker_id"],
                source=t["source_reference"],
                selection=t.get("selection"),
                outcome=t["execution_status"],
                cases=t.get("executed_case_count"),
                scope=t.get("semantic_status", "UNVERIFIED"),
                observed_failures=(t.get("public_failure_summary") or {}).get("counts", {}),
            )
        )
    info = state["project_graph"]
    leaves = {
        k: {
            f: x.get(f)
            for f in (
                "owner",
                "scope",
                "requirement_refs",
                "dependencies",
                "expected_product",
                "product_recipient",
                "product_kind",
                "consumes",
                "reviewer",
            )
        }
        for k, x in graph["work"].items()
        if not x["children"] and not x["completed"]
    }
    return dict(
        project_state=dict(
            requirements=public,
            versions=info.get("structural_facts", {}).get("owner_versions", {}),
            tests=checks,
            known_regressions=[t["id"] for t in checks if t["observed_failures"].get("regression")],
            trigger=(info.get("trigger") or {}).get("possible_gaps", []),
        ),
        work_obligations=leaves,
        organization_state=dict(
            version=graph["version"],
            members=graph["members"],
            roles=graph["roles"],
            links=graph["collaboration"],
            priority=graph["priority"],
        ),
        independent_evidence=products,
        resource_state=dict(
            **state["resources"],
            available=sorted(state["execution_access"]),
            opportunities=(info.get("trigger") or {}).get("members") or exposure,
        ),
    )


class Strategy(controller.Strategy):
    """Use the same lifecycle checks on offer and activation, with one coding prompt."""

    @property
    def worker_tool_names(self):
        return coding.worker_tools(self.organize)

    def apply(self, w, rt, state, decision):
        result = super().apply(w, rt, state, decision)
        for op in result.get("completed", ()):
            repair.remember(rt, op)
            if op.get("role") == "release_candidate" and op["operation"] == "TURN":
                rt.roles[op["member"]]["publication_request"] = op["version"]
        return result

    def assess(self, state, ask):
        if not self.organize:
            raise ValueError("Frozen organization")
        state = project_state(state)
        w = self.world
        current = (
            public_progress(w.handoff_runtime)
            if w.handoff_runtime is not None
            else dict(members=[], protected_next=None)
        )
        held = [
            key
            for key, c in state["candidates"].items()
            if handoff.interrupts(
                c["operations"], current["protected_next"], state["organization_graph"]
            )
            or handoff.replaces_pending(c["operations"], state)
        ]
        filtered = dict(
            state, candidates={k: c for k, c in state["candidates"].items() if k not in held}
        )
        actor = (state["project_graph"].get("candidate_validation") or {}).get("target_member")
        risks = base.world_evidence(w, actor) if actor in state["execution_access"] else None
        review = base.old.responsibilities(state, risks)
        review["verification_follow_up"] = base.followups(
            state, self.targets, w.audit_state()["tests"].values()
        )
        audit = w.audit_state()
        products = independent(
            audit, w._software()["patches"], w._bundle(A)[2]["included_patch_ids"]
        )
        data = decision_state(
            state,
            self.public,
            audit,
            products,
            {m: r.get("opportunities") for m, r in getattr(w.handoff_runtime, "roles", {}).items()},
        )

        candidate = versions.team_status(w, state["execution_access"], A)
        data["candidate_status"] = candidate
        data["repair_status"] = repair.repair_state(w, state["execution_access"])

        def offer(wire, phase):
            body = json.loads(wire["messages"][-1]["content"])
            if (body.get("repair") or {}).get("mode") != "confirm":
                body.update(
                    decision_state=data,
                    mismatch_questions=AXES,
                    combination_examples=BUNDLES,
                    handoff_status=current,
                    responsibility_review=review,
                    member_lifecycle=state["member_lifecycle"],
                )
                if "organization" in body:
                    body["organization"]["members"] = state["member_lifecycle"]
                    body["organization"]["priority"] = [
                        m
                        for m in body["organization"].get("priority", [])
                        if state["member_lifecycle"].get(m) == "ACTIVE"
                    ]
                versions.annotate_menu(body, candidate)
                policy.compact_choices(body)
                flow.present(body, state["organization_graph"]["work"])
                wire["messages"][0]["content"] = policy.MID_PROMPT
                wire["messages"][-1]["content"] = compact(body)
            return ask(wire, phase)

        # Use the checked three-field selector directly. Old prompt wrappers must
        # not alter the coding packet or expand a locked confirmation.
        proposal, trace = handoff.Strategy._assess(self, filtered, offer)
        trace[0].update(
            handoff_status=current,
            deferred_for_handoff=held,
            member_lifecycle=state["member_lifecycle"],
        )
        if trace[0]["phase"] == "no_feasible_change":
            trace[0].pop("reply", None)
            proposal = {"choice": "NO_FEASIBLE_CHANGE"}
        trace[0]["public_input_audit"] = dict(
            frame=identity(data),
            message_ids=[item["sequence"] for item in products["findings"]],
            offered=trace[0].get("phase") != "no_feasible_change",
        )
        return proposal, trace


def workflow(strategy, spec, arm, limit):
    solo = arm == "S"
    strategy.solo = solo
    stack = base.workflow(strategy, spec, limit, arm="S" if solo else "B")

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        if solo:
            w.__class__ = WorkerWorld
        else:
            # The bootstrap installs v222's bound method on this private instance.
            # Select the coding implementation before the first worker is created.
            w.__dict__.pop("org_current_identity", None)
            w.catalog = catalog.Catalog(POOL, w.has_osa)
            w.__class__ = World
            w.additional_scoped_roles = set(ROLES) - {"integrate"}
            with w.store.lock():
                w.state = w.store.load()
                w._software()["case"]["member_limits"].update(
                    max_live_members=4, max_cumulative_births=4
                )
                w.store.save(w.state)

            owner.observation.log.members = POOL

        class Profile(type(owner.membership_profile)):
            if not solo:
                runtime_type = CandidateRuntime
                port_type = observation.CodingPort
                worker_tools = w.catalog.names

            def wire_tools(self):
                if solo:
                    return feedback.read_schema(super().wire_tools())
                return w.catalog.wire()

        owner.membership_profile = Profile(True)
        # The two founding adapters predate installation. New members use this profile directly.
        if not solo:
            names = frozenset(t["function"]["name"] for t in owner.membership_profile.wire_tools())
            for adapter in owner.adapters.values():
                adapter.allowed_tool_names = names
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "condenser" and not solo:
            coding.clean_history(shown["messages"], w.control()["version"])
            meta.update(shown_wire=identity(shown), context_version=coding.VERSION)
            for item, msg in zip(meta.get("items", []), shown["messages"]):
                item["shown_hash"] = identity(msg)
        if role == "worker":
            msgs = shown["messages"]
            body = json.loads(msgs[-1]["content"])
            if not solo:
                for task in body["organization_context"]["assignments"]:
                    job = task["member_assignment"]
                    job["expected_products"] = [
                        ROLES.get(role, role) for role in job["expected_products"]
                    ]
            feedback.render(
                shown,
                body,
                solo,
                limit,
                w.audit_state()["tests"].values(),
                w.org_current_identity(actor),
            )
            if not solo:
                if actor == A:
                    ctx = body["decision_context"]
                    for row in ctx.get("handoff_status", {}).get("members", []):
                        row["change_kind"] = versions.share_state(w, row["member"])["kind"]
                    overlap = {}
                    for item in ctx["workspace"].get("available", []):
                        pid = item["id"]
                        common = set(w._patch(pid)["changed_paths"]) & set(
                            ctx["workspace"].get("paths", [])
                        )
                        if common:
                            overlap[pid] = sorted(common)[:6]
                    if overlap:
                        ctx["merge_preview"] = dict(
                            overlap=overlap,
                            guide="Compare alternatives before merging. Shared paths may conflict.",
                        )
                surface_state = coding.state(w, actor, rt)
                saved = surface_state.get("history") or {}
                if (
                    saved
                    and rt.roles[actor].get("publication_request") == saved["current"]
                    and versions.unpublished(w, actor)
                ):
                    body["decision_context"]["publication_request"] = dict(
                        version=saved["current"],
                        recipient=A,
                        instruction="The signer is waiting. Choose whether to share this version via fix_patch(message) or explain a blocker. No automatic publication.",
                    )
                coding.project(shown, body, meta.get("snapshots", []), surface_state, limit)
            meta.update(
                **base.old.base.prev.evidence.stamps(msgs, body["organization_context"], role),
                shown_wire=identity(shown),
                context_version="worker-feedback-r1" if solo else coding.VERSION,
            )
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(msgs[i])
        return shown, meta

    class Execution(stack.Execution):
        __init__ = base.old.base.prior.clone(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{
            **vars(stack),
            "install": install,
            "view": view,
            "Execution": Execution,
            "public_test_pool": None if solo else POOL,
        }
    )


class CandidateRuntime(base.Runtime):
    """Offer a bounded handoff at the budget edge. A worker may decline it."""

    def _release(self, budget):
        if not 2 * base.BOUND < budget["available_tokens"] <= 4 * base.BOUND:
            return None
        if min(budget["remaining_attempts"], budget["remaining_decisions"]) < 3:
            return None
        w = self.prepared.world
        active = set(w.organization_active_members()) - set(self.stopped) - set(self.work_ended)
        if A not in active or w.protocol()["terminal"] or w._conflicts(A):
            return None
        signer = self.roles[A]
        if signer.get("release_inbox") and not self.waiting.get(A):
            return A
        for actor in sorted(active - {A} - set(self.waiting)):
            if not versions.unpublished(w, actor):
                continue
            v = versions.share_state(w, actor)["version"]
            if self.roles[actor].get("release_offered") != v:
                return actor
        return None

    def delivery_window(self, budget):
        window = super().delivery_window(budget)
        if window:
            return window
        author = self._release(budget)
        if author:
            return author, (2 if author == A else 3) * base.BOUND
        return None

    def _step(self):
        before = self.opportunities
        release = self._release(self.team_budget.snapshot())
        release_version = (
            versions.share_state(self.prepared.world, release)["version"] if release else None
        )
        result = super()._step()
        actor = result.get("worker_id")
        if self.opportunities == before or actor not in self.roles:
            return result
        w = self.prepared.world
        tool = (result.get("decision") or {}).get("action")
        response = result.get("response") or {}
        if actor == A:
            self.roles[A].pop("release_inbox", None)
        elif (
            tool == "fix_patch"
            and response.get("ok")
            and versions.share_state(w, actor)["kind"] == "non_test_changes"
            and self.team_budget.snapshot()["available_tokens"] <= 4 * base.BOUND
        ):
            self.roles[A]["release_inbox"] = (response.get("result") or {}).get("patch_id")
        if release and release != A and release == actor:
            # Mark only the generation actually offered, not a new edit made on this turn.
            self.roles[actor]["release_offered"] = release_version
        if actor != A and response.get("ok") and tool in (versions.RECOVER, versions.RESOLVE):
            if (response.get("result") or {}).get("source_reference"):
                self.roles[actor]["handoff"] = versions.share_state(w, actor)
        return result
