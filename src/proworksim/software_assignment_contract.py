"""Versioned work orders for the managed coding team, backed by native events and permissions."""

from copy import deepcopy
from collections import defaultdict

from jsonschema import Draft202012Validator
from . import software_evidence_v262 as core
from . import software_work_scope as scope
from . import software_work_notices as notices
from . import software_work_test_evidence as checks
from . import software_peer_findings as findings
from . import software_public_regressions as regressions
from . import software_repair_verification as repair
from . import software_focused_public_check as focus
from .software_public_test_assignment import concrete_view
from . import software_delivery_steps as delivery
from . import software_work_lifecycle as lifecycle
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function
from .software_graph_controller_v228 import PROJECT
from .software_organization_patch_v247 import sha
from .software_public_test_history import root_pytest_nodes
from .software_stable_history_reference import stabilize
from .software_graph_execution_v230 import CALL_BOUND

VERSION = "assignment-contract-v276.4"
EVIDENCE_CLASSES = {
    "patch_fixed": "engineering",
    "test": "evidence",
    "navigation_v221:located": "evidence",
    "navigation_v222:located": "evidence",
    "navigation_v221:public_check_bound": "evidence",
    "organization_v141:candidate_reviewed": "evidence",
    "handoff": "coordination",
    "integrate": "coordination",
    "organization_v213:work_locally_completed": "coordination",
}
ADMIN_OPERATIONS = {
    "REMOVE_ROLE",
    "REMOVE_LINK",
    "REMOVE_DEPENDENCY",
    "REORDER",
    "RELEASE",
    "PAUSE",
    "RETIRE",
    "PRIORITIZE",
}


def administrative(ops):
    return bool(ops) and all(o["operation"] in ADMIN_OPERATIONS for o in ops)


def reference(event):
    identity = event.get("identity") or (event.get("completion") or {}).get("identity") or {}
    return event.get("source_reference") or identity.get("source_reference")


def evidence_class(event):
    if event["kind"] == "edit" and event.get("operation") == "integrate":
        return "coordination"
    return EVIDENCE_CLASSES.get(event["kind"])


def source_key(ref):
    return ref["object_id"] + "/" + ref["version_id"]


def event_key(event):
    """Equal observations on the same source cannot become new merely by receiving another sequence."""
    kind = event["kind"]
    version = event.get("files_sha256") or reference(event)
    if kind.endswith(":located"):
        return sha(["located", version, sorted(set(event.get("result_paths", [])))])
    if kind == "test":
        return sha(
            [
                kind,
                version,
                event.get("entry_metadata_sha256"),
                event.get("public_test_selection"),
                event.get("suite"),
                event.get("passed"),
                root_pytest_nodes(event),
                (event.get("public_execution") or {}).get("execution", {}).get("counts"),
            ]
        )
    if kind == "patch_fixed":
        return sha([kind, event.get("diff_sha256"), version])
    if kind == "handoff":
        return sha([kind, event.get("patch_id"), event.get("recipient")])
    if evidence_class(event) == "coordination":
        return sha(
            [
                kind,
                version,
                event.get("task_id"),
                event.get("patch_id"),
                event.get("included_patch_ids"),
                (event.get("completion") or {}).get("work_epoch"),
            ]
        )
    return sha(
        [
            kind,
            version,
            {
                k: event.get(k)
                for k in (
                    "requirement_id",
                    "public_input",
                    "expected_result",
                    "check_path",
                    "patch_id",
                    "verdict",
                )
            },
        ]
    )


def usable_event(e):
    if not evidence_class(e) or not reference(e):
        return False
    if e["kind"] == "test":
        return e.get("executed") is True
    if e["kind"].endswith(":located"):
        return bool(e.get("result_paths"))
    return True


def event_paths(event):
    paths = (
        set(event.get("paths", []))
        | set(event.get("result_paths", []))
        | set(event.get("changed_paths", []))
    )
    if event.get("check_path"):
        paths.add(event["check_path"])
    paths.update((event.get("public_test_selection") or {}).get("targets", []))
    return {p.split("::", 1)[0] for p in paths}


def adoption_link(world, product, event):
    if (
        event.get("actor_id") != product["receiver"]
        or event["sequence"] <= product["delivery_sequence"]
    ):
        return None
    if event["kind"] not in {
        "edit",
        "patch_fixed",
        "test",
        "organization_v216:delivered",
        "integrate",
    }:
        return None
    if event["kind"] == "test" and not event.get("executed"):
        return None
    proofs = [world.state["software_events"][n - 1] for n in product["evidence_sequences"]]
    if any(
        e.get("patch_id")
        and (
            e["patch_id"] == event.get("patch_id")
            or e["patch_id"] in event.get("included_patch_ids", [])
        )
        for e in proofs
    ):
        return "same_immutable_patch"
    if event["kind"] == "test" and reference(event) == product["source_reference"]:
        return "test_on_product_source"
    if any(event_paths(e) & event_paths(event) for e in proofs):
        return "receiver_action_on_cited_path"
    return None


def package_ids(j, world):
    work = world.dynamic()["work"]
    scoped = [o["package"] for o in j["patch"]["operations"] if o["operation"] == "SCOPE_WORK"]
    if scoped:
        return scoped
    packages = {o["task"] for o in j["patch"]["operations"] if o.get("task") in work}
    origin = j["decision"]["product"]["source"]
    if origin in work:
        packages = {origin}
    if not packages:
        packages = {k for k, v in work.items() if not v["children"] and origin in v["scope"]}
    return sorted(packages)


def patch_refs(w, actor):
    values = {}
    for pid, patch in w._software()["patches"].items():
        ref = patch["source_reference"]
        artifact = w.state["artifacts"][ref["object_id"]]
        if w._can_read(actor, PROJECT, artifact, ref["version_id"]):
            values[pid] = ref
    return values


def assignment_choices(w, actor):
    choices = []
    journal = w.audit_state()["patch_journal"]
    orders = [
        (key, j)
        for key, j in journal.items()
        if j["status"] == "CHANGE"
        and not j.get("released_at")
        and j.get("expected", {}).get("producer") == actor
        and j.get("decision", {}).get("product")
        and not administrative(j["patch"]["operations"])
    ]
    if not orders:
        return choices
    visible = sorted(
        [
            *w.reachable_events(actor),
            *(e for e in w.state["software_events"] if e.get("actor_id") == actor),
        ],
        key=lambda e: e["sequence"],
    )
    for key, j in orders:
        cut = j["after_sequence"]
        background = {e["sequence"] for e in visible if e["sequence"] <= cut and usable_event(e)}
        known = {event_key(e) for e in visible if e["sequence"] in background}
        used = {
            k
            for p in w.audit_state().get("products", {}).values()
            if p["order"] != key
            for k in p.get("evidence_keys", [])
        }
        prefix_paths = {p for e in visible if e["sequence"] <= cut for p in event_paths(e)}
        prefix_paths.update(w.audit_state().get("opening_file_hints", []))
        sources = defaultdict(list)
        receiver = j["decision"]["product"]["receiver"]
        packages = package_ids(j, w)
        requested = j["decision"]["product"]["kind"]
        for e in visible:
            if e["sequence"] <= cut or e.get("actor_id") != actor or not usable_event(e):
                continue
            if e.get("task_id") and e["task_id"] not in packages:
                continue
            if e["kind"] == "handoff" and e.get("recipient") != receiver:
                continue
            if requested == "code" and evidence_class(e) != "engineering":
                continue
            if requested in {"validation", "counterexample"} and e["kind"] not in {
                "test",
                "navigation_v221:public_check_bound",
                "organization_v141:candidate_reviewed",
            }:
                continue
            fingerprint = event_key(e)
            if fingerprint in known or fingerprint in used:
                continue
            if e["kind"].endswith(":located") and not event_paths(e) - prefix_paths:
                continue
            target = j.get("target_reference")
            if (
                target
                and reference(e) != target
                and not (
                    e.get("files_sha256")
                    and e["files_sha256"] == j.get("target_files_sha256")
                    and e.get("entry_metadata_sha256") == j.get("target_metadata_sha256")
                )
            ):
                continue
            sources[source_key(reference(e))].append(e["sequence"])
        for task in packages:
            work = w.dynamic()["work"][task]
            scope = work.get("requirement_refs", work["scope"])
            origin = j["decision"]["product"]["source"]
            scope = [origin] if origin in scope else list(scope)
            for version, seqs in sources.items():
                choices.append(
                    dict(
                        order=key,
                        task=task,
                        receiver=receiver,
                        scope=scope,
                        source=version,
                        new=seqs,
                        background=sorted(background),
                    )
                )
    return choices


def enum(values):
    return {"enum": sorted(set(values))}


def event_array(sequences):
    return dict(type="array", minItems=1, maxItems=8, uniqueItems=True, items=enum(sequences))


def declarations(tools):
    for t in tools:
        fn = t.get("function", t)
        if fn["name"] == "send_message":
            fn["parameters"]["properties"]["work_disposition"] = {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "id", "reason"],
                "properties": {
                    "kind": {"enum": ["release_optional_order", "decline_product"]},
                    "id": {"type": "string"},
                    "reason": {"type": "string", "minLength": 1, "maxLength": 600},
                },
                "description": "The intended consumer may release an auxiliary assignment or decline a received product. This sends a real message and preserves all required work.",
            }
        if fn["name"] in {"complete_work", "complete_evidence", "submit_integration"}:
            fn["parameters"]["properties"]["failure_disposition"] = {
                "type": "object",
                "additionalProperties": False,
                "required": ["groups", "reason"],
                "properties": {
                    "groups": {
                        "type": "array",
                        "minItems": 1,
                        "uniqueItems": True,
                        "items": {"type": "string"},
                    },
                    "reason": {"type": "string", "minLength": 1, "maxLength": 600},
                    "evidence_sequence": {"type": "integer", "minimum": 1},
                },
                "description": "Optional. Emit this object once. Copy the applicable IDs from public_failure_summary.open_group_ids; reason is 1–600 characters, distinct from the submission message. If citing evidence_sequence, use an actual public test receipt for this exact source version. A confirmed regression "
                "requires a subsequent, requirement-verified passing public check or a successful rerun.",
            }
        if fn["name"] == "dynamic_status":
            fn["parameters"]["allOf"] = [
                {
                    "if": {"required": ["view"], "properties": {"view": {"const": "package"}}},
                    "then": {"required": ["task_id"]},
                },
                {
                    "if": {"required": ["task_id", "view"]},
                    "then": {"properties": {"view": {"const": "package"}}},
                },
                *[
                    {
                        "if": {"required": [key]},
                        "then": {
                            "required": ["view"],
                            "properties": {"view": {"const": "organization"}},
                        },
                    }
                    for key in ("after_sequence", "limit")
                ],
            ]
        if fn["name"] == "send_message":
            schema = fn["parameters"]
            schema["properties"]["finding"] = dict(
                type="string",
                minLength=1,
                maxLength=600,
                description="Optional public engineering finding for the project graph. State the behavior or counterexample to check.",
            )
            schema["properties"]["finding_response"] = deepcopy(findings.RESPONSE)
            schema["properties"]["organization_request"]["properties"]["file_scope"] = dict(
                type="object",
                required=["worker", "paths"],
                additionalProperties=False,
                properties=dict(
                    worker={"type": "string"},
                    paths=dict(
                        type="array",
                        minItems=1,
                        maxItems=16,
                        uniqueItems=True,
                        items={"type": "string", "minLength": 1, "maxLength": 512},
                    ),
                ),
            )
            fn["description"] += (
                " For file delegation, send organization_request.file_scope with the worker and exact paths. "
                "A chat agreement requests a decision; check ownership before editing. "
                "OSA sees the triggering scoped message when it must approve a channel. The peer receives it only after an actual send."
                " Source-linked technical concerns in delivered work messages are summarized for OSA. "
                "Use finding_response to report a tested case or explain why a finding is declined."
            )
            # SDK parsing happens before native dispatch. The actor-specific projection
            # narrows these same typed IDs to the objects visible at this opportunity.
            props = {
                k: dict(type="string", minLength=1)
                for k in ("assignment_id", "work_package_id", "requirement_id", "source_version")
            }
            seqs = dict(
                type="array",
                minItems=1,
                maxItems=8,
                uniqueItems=True,
                items=dict(type="integer", minimum=1),
            )
            props.update(new_evidence_sequences=seqs, background_evidence_sequences=seqs)
            schema["properties"]["work_product"] = dict(
                type="object",
                properties=props,
                required=[k for k in props if k != "background_evidence_sequences"],
                additionalProperties=False,
            )
            schema["required"] = ["recipient"]
    return tools


class Runtime(core.Profile.runtime_type):
    def should_offer_finish_review(self, actor):
        if actor == core.FINAL:
            return True
        world = self.prepared.world
        if actor in world.control().get("priority", ()):
            return True
        duties = (world.protocol().get("graph_control") or {}).get("duties", {})
        if any(
            d.get("status") == "pending" and actor in (d["owner"], d["recipient"])
            for d in duties.values()
        ):
            return True
        audit = world.audit_state()
        supplied = {p["order"] for p in audit.get("products", {}).values()}
        if any(
            key not in supplied
            and j["status"] == "CHANGE"
            and not j.get("released_at")
            and j.get("decision", {}).get("product")
            and j.get("expected", {}).get("producer") == actor
            and not administrative(j["patch"]["operations"])
            for key, j in audit["patch_journal"].items()
        ):
            return True
        for tid, work in world.dynamic()["work"].items():
            if work["children"]:
                continue
            if not work["completion"] and (
                world._task(tid)["owner"] == actor or work.get("reviewer") == actor
            ):
                return True
            if (
                not world._review_needed(tid)
                or actor in work["authors"]
                or work.get("reviewer") not in (None, actor)
            ):
                continue
            if not work["completion"] or not world._review_for_completion(tid):
                return True
        return False

    def delivery_window(self, budget):
        world = self.prepared.world
        work = world.dynamic()["work"]
        turns = min(budget["remaining_attempts"], budget["remaining_decisions"])
        # Above this bound even the longest ordinary review path per leaf fits. Avoid
        # resolving source trees on early turns just to discover ample budget.
        max_steps = 5 * sum(not p["children"] for p in work.values()) + 3
        if budget["available_tokens"] > max_steps * CALL_BOUND and turns > max_steps:
            return None
        if (
            world.protocol()["terminal"]
            or core.FINAL in self.stopped
            or core.FINAL in self.work_ended
            or not any(p["completion"] or p["authors"] for p in work.values())
        ):
            return None
        ready = world._action_delivery_readiness(core.FINAL, PROJECT)
        unfinished = [tid for tid, p in work.items() if not p["children"] and not p["completion"]]
        peers = world.available_workers().difference({core.FINAL}, self.stopped, self.work_ended)
        signer_finishing = bool(
            unfinished
            and all(world._task(t)["owner"] == core.FINAL for t in unfinished)
            and any(core.FINAL in work[t]["authors"] for t in unfinished)
            and not any(self.should_offer_finish_review(m) for m in peers)
        )
        sequence = delivery.closing_sequence(ready, signer_finishing=signer_finishing)
        if not sequence:
            return None
        bounds = delivery.request_bounds(budget)
        reserve = delivery.reserved_tokens(sequence, bounds)
        if (
            budget["available_tokens"]
            > reserve + max((bounds.get(m, CALL_BOUND) for m in self.labels), default=CALL_BOUND)
            and turns > len(sequence) + 1
        ):
            return None
        step = sequence[0]
        actor = step["actor"]
        if (
            actor not in world.available_workers()
            or actor in self.stopped
            or actor in self.work_ended
        ):
            return None
        # Let the strategist process a missing channel/recipient before allocating more
        # worker turns to an action that cannot yet go through.
        requests = world.control().get("channel_requests", {}).values()
        if step.get("needs_channel") and any(
            r["patch_id"] == step["patch_id"]
            and r["recipient"] == step["arguments"]["to_member"]
            and r["status"] == "pending"
            for r in requests
        ):
            return None
        if step.get("organization_needed"):
            return None
        return actor, reserve

    def signer_need(self, budget=None):
        if budget is None:
            budget = self.team_budget.snapshot()
        if (
            budget["available_tokens"] < 2 * CALL_BOUND
            or min(budget["remaining_attempts"], budget["remaining_decisions"]) <= 1
        ):
            self.sync_members()
            world = self.prepared.world
            actor = core.FINAL
            if (
                actor in world.available_workers()
                and actor not in self.stopped
                and actor not in self.work_ended
                and not world.protocol()["terminal"]
            ):
                ready = world._action_delivery_readiness(actor, PROJECT)
                final = ready["final_validation"]
                tree = final.get("tree_hash")
                if tree and ready["ready_to_submit"]:
                    return tree
                if tree and world._editable_packages(actor):
                    others = world.available_workers().difference(
                        {actor}, self.stopped, self.work_ended
                    )
                    # Preserve real peer work, addressed review and queued duties. A stale
                    # read-only observer cannot test or repair the signer's current content.
                    if (
                        others
                        and not set(world.control().get("priority", ())).intersection(others)
                        and all(
                            not world._editable_packages(m)
                            and world._tree_hash(m, world.org_current_identity(m)) != tree
                            and not (
                                final.get("patch_id")
                                and world._review_scopes(m, world._patch(final["patch_id"]))
                            )
                            for m in others
                        )
                    ):
                        latest = next(
                            (
                                r["test_sequence"]
                                for r in reversed(world.audit_state()["tests"].values())
                                if r["tree_hash"] == tree and r["worker_id"] == actor
                            ),
                            None,
                        )
                        return (tree, latest, "repair")
        return None

    def closing_tree(self, budget=None):
        key = self.signer_need(budget)
        previous = getattr(self, "_closing_turn", None)
        if key and (
            not previous
            or previous[0] != key
            or previous[1] == self.roles[core.FINAL]["opportunities"]
        ):
            return key
        return None

    def select_next(self):
        budget = self.team_budget.snapshot()
        window = self.delivery_window(budget)
        tree = None if window else self.closing_tree(budget)
        if window or tree:
            actor = window[0] if window else core.FINAL
            if tree:
                self._closing_turn = (tree, self.roles[actor]["opportunities"])
            self.waiting.pop(actor, None)
            self._selected = self.schedule.choose({actor})
            self.cursor = self.labels.index(actor)
            self.organization_blocked = False
            return deepcopy(self._selected)
        return super().select_next()

    def strategy_allowance(self):
        budget = self.team_budget.snapshot()
        window = self.delivery_window(budget)
        reserve = window[1] if window else delivery.opening_reserve(budget, self.labels)
        # An outstanding access request can itself be the prerequisite for a closing
        # action. Give the strategy its usual measured admission in that case.
        if window is None and any(
            r["status"] == "pending"
            for r in self.prepared.world.control().get("channel_requests", {}).values()
        ):
            reserve = min(reserve, max(0, budget["available_tokens"] - CALL_BOUND))
        return max(0, budget["available_tokens"] - reserve)

    def _step(self):
        selection = self._selected or self.select_next()
        budget = self.team_budget.snapshot()
        limit = getattr(self.team_budget, "native_allocation", None)
        if selection is None or limit is None:
            return super()._step()
        actor = selection["member"]
        self._selected = selection
        bounds = delivery.request_bounds(budget)
        current = bounds.get(actor, CALL_BOUND)
        window = self.delivery_window(budget)
        reserve = window[1] if window else delivery.opening_reserve(budget, self.labels)
        available = budget["available_tokens"]
        if window and window[0] == actor:
            hold = max(0, reserve - current)
            reason = "closing actor, protect later roles"
        elif available > reserve + CALL_BOUND:
            hold = reserve
            reason = "ordinary work, protect closing roles"
        else:
            # No actionable closing path yet. An actual worker turn may be needed to
            # produce or repair the first candidate. Do not deadlock on a nominal hold.
            hold = max(0, available - CALL_BOUND)
            reason = "allow progress or address a prerequisite"
        hold = min(hold, max(0, available - CALL_BOUND))
        allocation = dict(
            member=actor,
            available=available,
            estimate=reserve,
            held_for_later=hold,
            reason=reason,
            opportunity=self.opportunities + 1,
        )
        self.recorder.record("delivery_budget_v273", allocation, worker_id=actor)
        self.active_delivery_allocation = allocation
        self.team_budget.native_allocation = limit - hold
        try:
            return super()._step()
        finally:
            self.active_delivery_allocation = None
            self.team_budget.native_allocation = limit


class Profile(core.Profile):
    runtime_type = Runtime

    def wire_tools(self):
        return declarations(super().wire_tools())


def result_spec(choice):
    props = dict(
        assignment_id={"const": choice["order"]},
        work_package_id={"const": choice["task"]},
        requirement_id=enum(choice["scope"]),
        source_version={"const": choice["source"]},
        new_evidence_sequences=event_array(choice["new"]),
    )
    required = list(props)
    if choice["background"]:
        props["background_evidence_sequences"] = event_array(choice["background"])
    return dict(type="object", properties=props, required=required, additionalProperties=False)


def bind_patch_parameter(fn, patch_ids):
    props = fn["parameters"]["properties"]
    if (
        fn["name"] in {"read_file", "list_files", "search_repository", "search_file", "locate_work"}
        and "patch_id" in props
    ):
        if patch_ids:
            props["patch_id"] = {**props["patch_id"], **enum(patch_ids)}
        else:
            del props["patch_id"]


def restrict_tools(tools, w, actor):
    patches = patch_refs(w, actor)
    reviewable = {
        pid
        for pid in patches
        if w._artifact_current(w._patch(pid)) and getattr(w, "can_retest", w._review_scopes)(actor, w._patch(pid))
    }
    opened = {
        pid
        for pid, view in w.dynamic().get("review_views", {}).get(actor, {}).items()
        if pid in reviewable and view["identity"] == w.org_patch_identity(pid)
    }
    if not opened:
        tools[:] = [r for r in tools if r.get("function", r)["name"] != "run_patch_review_tests"]
    if not getattr(w, "allow_unbound_publication", False) and not any(
        w._task(t)["owner"] == actor and not row["children"]
        for t, row in w.dynamic()["work"].items()
    ):
        tools[:] = [r for r in tools if r.get("function", r)["name"] != "fix_patch"]
    for row in tools:
        fn = row.get("function", row)
        name = fn["name"]
        params = fn["parameters"]
        props = params["properties"]
        if name == "record_public_check":
            props["requirement_id"] = enum(w.dynamic()["requirements"])
        if name in {"open_patch_review", "run_patch_review_tests", "org_review_patch"}:
            props["patch_id"] = {
                **props["patch_id"],
                **enum(opened if name == "run_patch_review_tests" else reviewable),
            }
        bind_patch_parameter(fn, patches)
        if name != "send_message":
            continue
        if "work_disposition" not in props:
            continue
        pending_dispositions = lifecycle.dispositions(w, actor)
        if pending_dispositions:
            kind_schema = props["work_disposition"]
            kind_schema["properties"]["id"] = enum(k for k, _ in pending_dispositions)
            kind_schema["allOf"] = [
                {
                    "if": {"properties": {"kind": {"const": kind}}},
                    "then": {
                        "properties": {"id": enum(k for k, c in pending_dispositions if c == kind)}
                    },
                }
                for kind in {c for _, c in pending_dispositions}
            ]
        else:
            props.pop("work_disposition", None)
        choices = assignment_choices(w, actor)
        if choices:
            props["work_product"] = {"anyOf": [result_spec(c) for c in choices]}
        else:
            props.pop("work_product", None)
        adoptions = []
        for k, v in w.audit_state().get("products", {}).items():
            if v["receiver"] != actor:
                continue
            seqs = [
                e["sequence"]
                for e in w.state["software_events"][v["delivery_sequence"] :]
                if adoption_link(w, v, e)
            ]
            if seqs:
                adoptions.append(
                    dict(
                        type="object",
                        properties=dict(product={"const": k}, action_sequence=enum(seqs)),
                        required=["product", "action_sequence"],
                        additionalProperties=False,
                    )
                )
        if adoptions and "adoption" in props:
            props["adoption"] = {"anyOf": adoptions}
        else:
            props.pop("adoption", None)
        # Keep ordinary peer communication available. Structured results carry their own routing.
        params["required"] = ["recipient"]
        params.setdefault("allOf", []).append(
            {
                "if": {"required": ["work_product"]},
                "then": {"required": ["body"]},
                "else": {"required": ["task_id"]},
            }
        )
        if choices:
            params["allOf"].append(
                {
                    "if": {"required": ["work_product"]},
                    "then": {
                        "anyOf": [
                            {
                                "properties": {
                                    "recipient": {"const": c["receiver"]},
                                    "task_id": {"const": c["task"]},
                                    "work_product": {
                                        "properties": {
                                            "assignment_id": {"const": c["order"]},
                                            "work_package_id": {"const": c["task"]},
                                        }
                                    },
                                }
                            }
                            for c in choices
                        ]
                    },
                }
            )
        fn["description"] += (
            " For a work product use the scoped assignment, package, requirement, exact source and your new receipt. Background references are optional. For an ordinary peer message use task_id and body."
        )


class World(core.World):
    file_scope_offers = scope.offers
    create_file_scope = scope.create

    def receiver_baseline(self, member):
        return lifecycle.knowledge(
            self, member, len(self.state["software_events"]), event_key, usable_event
        )

    def outstanding_exit_work(self, member):
        return lifecycle.exit_blockers(self, member)

    def record_work_transition(self, op, old_owner, children):
        old = self._operation_context
        self._operation_context = {
            **(old or {}),
            "operation_id": "osa:" + self._workflow_decision + ":" + sha(op)[:16],
        }
        try:
            if op["operation"] == "OWNER" and old_owner != op["member"]:
                self._event_dynamic(
                    op["member"],
                    "work_reassigned",
                    task_id=op["task"],
                    previous_owner=old_owner,
                    origin="organization_controller",
                )
            elif op["operation"] == "MERGE":
                for t in children:
                    self._event_dynamic(
                        op["member"],
                        "redundant_package_cancelled",
                        task_id=t,
                        parent=op["task"],
                        origin="organization_controller",
                    )
        finally:
            self._operation_context = old

    def _action_integrate_patch(self, actor, project_id, patch_id):
        result = super()._action_integrate_patch(actor, project_id, patch_id)
        identity = self.org_current_identity(actor)
        self._event_dynamic(
            actor,
            "product_integrated",
            patch_id=patch_id,
            conflicts=result.get("conflict_count", len(result.get("conflicts", ()))),
            **identity,
        )
        return result

    def baseline_tree(self, actor):
        if not hasattr(self, "_assignment_baseline_hash"):
            base = self._bundle(actor, baseline=True)[2]
            self._assignment_baseline_hash = core.tree_manifest(
                base["files"], base["entry_metadata"]
            )["tree_sha256"]
        return self._assignment_baseline_hash

    def restore_evidence(self):
        audit = self.audit_state()
        known = audit["tests"]
        journals = audit.setdefault("public_case_journals", {})
        rebuild = any(
            journals.get(seq, {}).get("revision") != regressions.CASE_JOURNAL_REVISION
            for seq in known
        )
        super().restore_evidence()
        if rebuild:
            journals.clear()
            audit["failed_public_cases"] = {}
            for event in self.state["software_events"]:
                if event.get("kind") == "test" and event.get("executed"):
                    self.test_receipt(event)
        if "peer_findings" not in audit:
            restored = audit["peer_findings"] = {}
            for e in self.state["software_events"]:
                if e["kind"] == "work_message" and e.get("recipient") and e.get("body"):
                    report = findings.extract(e["body"])
                    if report:
                        restored[str(e["sequence"])] = dict(
                            sequence=e["sequence"],
                            sender=e["actor_id"],
                            recipient=e["recipient"],
                            task=e.get("task_id"),
                            sender_version=None,
                            status="open",
                            restored_from_public_message=True,
                            **report,
                        )

    def _test_paths(self, actor, event):
        files = self._bundle(actor, reference=event["source_reference"])[2]["files"]
        return checks.paths_for(event, files, checks.node_outcomes(event, files))

    def test_receipt(self, event, patch_id=None, report=None):
        receipt = super().test_receipt(event, patch_id, report)
        journals = self.audit_state().setdefault("public_case_journals", {})
        seq = str(receipt["test_sequence"])
        if seq not in journals:
            files = self._bundle(event["actor_id"], reference=event["source_reference"])[2]["files"]
            nodes = checks.node_outcomes(event, files)
            receipt.update(
                executed_case_count=len(nodes),
                selected_files=checks.paths_for(event, files, nodes),
                case_evidence="named_cases" if nodes else "selection_and_counts_only",
                behavior_evidence=receipt.get("behavior_evidence")
                or ("recorded_claim" if receipt["requirement_claims"] else "no_bound_check"),
                named_outcomes_digest=sha(sorted(nodes.items())) if nodes else None,
            )
            receipt["on_baseline_content"] = receipt["tree_hash"] == self.baseline_tree(
                event["actor_id"]
            )
            if report and report.get("report_id"):
                receipt["test_id"] = report["report_id"]
            public = event.get("public_execution") or {}
            comparison = public.get("baseline_comparison") or {}
            if (
                comparison.get("candidate_tree") != receipt["tree_hash"]
                or comparison.get("selection") != receipt["selection"]
            ):
                comparison = {}
            # Older frozen receipts did not include the changed-test list. Resolve it
            # from that version's recorded files without copying later candidate data.
            journal_comparison = comparison
            if (
                not receipt["on_baseline_content"]
                and "changed_test_files" not in comparison
                and any(status in {"error", "failed"} for status in nodes.values())
            ):
                original = self._bundle(event["actor_id"], baseline=True)[2]["files"]
                paths = {n.partition("::")[0] for n, status in nodes.items() if status != "passed"}
                changed = sorted(p for p in paths if p in files and original.get(p) != files[p])
                journal_comparison = {
                    **comparison,
                    "candidate_tree": receipt["tree_hash"],
                    "selection": receipt["selection"],
                    "changed_test_files": changed,
                }
                reference = self._earlier_public_reference(event)
                if reference and not comparison.get("failures"):
                    reference_facts = regressions.case_facts(
                        reference["public_execution"], original
                    )
                    current_facts = regressions.case_facts(public, files)
                    tags = regressions.compare(
                        {"nodes": reference_facts[0], "errors": reference_facts[1]},
                        current_facts,
                        files,
                        original,
                    )
                    journal_comparison.update(
                        status="compared",
                        failures=tags,
                        baseline_test_sequence=reference["sequence"],
                    )
                    comparison = journal_comparison
            journals[seq] = regressions.journal(
                event, receipt, files, comparison=journal_comparison, nodes=nodes
            )
            groups = regressions.summarize(journals[seq]["failed"])
            receipt["public_failure_summary"] = regressions.presentation(groups)
            receipt["named_failures"] = [
                {
                    k: g[k]
                    for k in (
                        "node",
                        "exception",
                        "detail",
                        "project_site",
                        "count",
                        "classification",
                        "failure_stage",
                        "next_check",
                    )
                    if k in g
                }
                for g in receipt["public_failure_summary"].get("groups", [])
                if g.get("node")
            ]
            if comparison:
                receipt["baseline_comparison"] = {
                    k: v for k, v in comparison.items() if k != "failures"
                }
            identity_key = receipt["tree_hash"]
            outstanding = (
                self.audit_state()
                .setdefault("failed_public_cases", {})
                .setdefault(identity_key, {})
            )
            for name, status in nodes.items():
                if status == "passed":
                    outstanding.pop(name, None)
                else:
                    outstanding[name] = event["sequence"]
        return receipt

    def _earlier_public_reference(self, event):
        current = (event.get("public_execution") or {}).get("execution") or {}
        observer = (current.get("test_evidence") or {}).get("observer_sha256")
        if (
            not observer
            or not current.get("argv")
            or not current.get("command_executed")
            or current.get("timed_out")
            or current.get("hidden_evaluator")
        ):
            return None
        for prior in reversed(self.state["software_events"][: event["sequence"] - 1]):
            ex = (prior.get("public_execution") or {}).get("execution") or {}
            if (
                prior.get("kind") == "test"
                and prior.get("executed")
                and ex.get("command_executed")
                and not ex.get("timed_out")
                and not ex.get("hidden_evaluator")
                and ex.get("input_tree_sha256") == self._assignment_baseline_hash
                and ex.get("argv") == current["argv"]
                and ex.get("public_test_selection") == current.get("public_test_selection")
                and (ex.get("test_evidence") or {}).get("observer_sha256") == observer
            ):
                return prior
        return None

    def repair_verification(self, actor, identity, task_id=None):
        goal = getattr(self, "repair_verification_goal", None)
        if not goal:
            return None
        if task_id is not None and goal["requirement"] not in self.dynamic()["work"].get(
            task_id, {}
        ).get("scope", ()):
            return None
        evidence = repair.assess(
            self.audit_state()["tests"].values(),
            self._tree_hash(actor, identity),
            goal,
            self.baseline_tree(actor),
        )
        if evidence["status"] == "open":
            from .software_public_probe_examples import usage_examples

            cache = self.__dict__.setdefault("_public_probe_examples", {})
            if goal["id"] not in cache:
                files = self._bundle(actor, baseline=True)[2]["files"]
                cache[goal["id"]] = usage_examples(files, goal["route"])
            evidence["public_usage_examples"] = cache[goal["id"]]
        return evidence

    def _require_repair_witness(self, actor, task_id=None):
        if not getattr(self, "repair_verification_goal", None):
            return
        result = self.repair_verification(actor, self.org_current_identity(actor), task_id)
        if result and result["status"] == "open":
            self.org_reject(
                "The declared repair check is still open. " + result["next_check"],
                "repair_verification_open",
                repair_verification=result,
            )

    def _action_complete_work(self, actor, project_id, task_id, patch_id):
        if getattr(self, "repair_verification_goal", None):
            self._owned_leaf(actor, task_id)
            self._require_repair_witness(actor, task_id)
        return super()._action_complete_work(actor, project_id, task_id, patch_id)

    def _action_complete_evidence(
        self, actor, project_id, task_id, requirements, test_sequence, reason
    ):
        if getattr(self, "repair_verification_goal", None):
            self._owned_leaf(actor, task_id)
            self._require_repair_witness(actor, task_id)
        return super()._action_complete_evidence(
            actor, project_id, task_id, requirements, test_sequence, reason
        )

    def _action_submit_integration(self, actor, project_id, message=""):
        if actor == core.FINAL:
            self._require_repair_witness(actor)
        return super()._action_submit_integration(actor, project_id, message)

    def _action_delivery_checklist(self, actor, project_id):
        result = super()._action_delivery_checklist(actor, project_id)
        if not getattr(self, "repair_verification_goal", None):
            return result
        proof = self.repair_verification(core.FINAL, self.org_current_identity(core.FINAL))
        for p in result["packages"]:
            if proof["requirement"] in p["scope"]:
                p["repair_verification"] = proof
                if proof["status"] == "open":
                    p["missing"].append("repair_verification_open")
        result["package_chain_ready"] = all(not p["missing"] for p in result["packages"])
        return result

    def final_validation(self, actor, detailed=False):
        view = super().final_validation(actor, detailed=detailed)
        proof = self.repair_verification(core.FINAL, view)
        if proof:
            view["repair_verification"] = repair.public_summary(proof)
        comparison = repair.public_assessment(
            self.audit_state()["tests"].values(), view["tree_hash"]
        )
        if comparison:
            view["public_repair_evidence"] = comparison
        groups = regressions.pending(self, core.FINAL, view, include_nodes=True)
        if groups:
            targets = regressions.rerun_targets(
                groups, view["source_reference"], self.audit_state()["tests"]
            )
            if targets:
                view["outstanding_public_checks"] = targets
            summary = regressions.presentation(groups)
            view["public_failure_summary"] = summary
            view["still_failing_public_cases"] = {
                "count": sum(g["count"] for g in groups),
                "examples": [
                    (g["node"], g["test_sequence"]) for g in summary["groups"] if g.get("node")
                ],
            }
            if summary["open_count"]:
                view.update(stage="PUBLIC_FAILURES_NEED_REVIEW", exact_final_test=None)
            else:
                earlier = self._eligible_passing_test(core.FINAL, view, [])
                if earlier:
                    view.update(
                        stage="TESTED_WITH_RECORDED_FAILURES"
                        if view["stage"] != "SUBMITTED"
                        else "SUBMITTED",
                        exact_final_test=earlier["sequence"],
                    )
                elif all(g["classification"] == "also_on_baseline" for g in groups):
                    view["next_public_check"] = (
                        "Run a focused public check of the requested behavior on the current integration. The original-tree failures remain recorded; this tree still needs a passing execution."
                    )
        return view

    def _eligible_passing_test(self, actor, identity, tids):
        cutoff = max((self.dynamic()["reopened_at"].get(t, 0) for t in tids), default=0)
        for row in sorted(
            self.audit_state()["tests"].values(), key=lambda r: r["test_sequence"], reverse=True
        ):
            if (
                row["worker_id"] == actor
                and core.same_source(row, identity)
                and row["execution_status"] == "PASSED"
                and row["test_sequence"] > cutoff
                and all(self.epoch(t) == n for t, n in row["work_epochs"].items())
            ):
                return self.state["software_events"][row["test_sequence"] - 1]
        return None

    def _fresh_test(self, actor, identity, tids, *, must_pass=False):
        if must_pass:
            groups = regressions.pending(self, actor, identity, include_nodes=True)
            summary = regressions.presentation(groups)
            if summary.get("open_count"):
                self.org_reject(
                    ("Recheck the outstanding tests on this version to confirm prerequisite work. "
                     "These checks do not prevent the signer from submitting."
                     if getattr(self, "coding_products", False) else
                     "Rerun the outstanding tests or original incomplete selections on the corrected version, or use "
                     "failure_disposition for a source-bound justification. A narrower green selection did not check these cases."),
                    "open_public_failures",
                    source=identity["source_reference"],
                    public_failure_summary=summary,
                    outstanding_public_checks=regressions.rerun_targets(groups, identity["source_reference"], self.audit_state()["tests"]),
                )
            if groups and (passed := self._eligible_passing_test(actor, identity, tids)):
                return passed
        return super()._fresh_test(actor, identity, tids, must_pass=must_pass)

    def _action_delivery_readiness(self, actor, project_id):
        result = super()._action_delivery_readiness(actor, project_id)
        view = result["final_validation"]
        summary = view.get("public_failure_summary") or {}
        if summary.get("open_count"):
            result["ready_to_submit"] = False
            result["state"] = "PUBLIC_FAILURES_NEED_REVIEW"
            result["gaps"].append({"kind": "open_public_failures", "count": summary["open_count"]})
            result["next_actions"] = [
                {"actor": core.FINAL, "tool": "run_tests", "public_failure_summary": summary},
                *(
                    a
                    for a in result.get("next_actions", [])
                    if a.get("tool") != "submit_integration"
                ),
            ]
        elif summary and view.get("exact_final_test") and not result.get("terminal"):
            result["last_public_test"] = result["final_test"]
            result["final_test"] = self._test_summary(
                self.state["software_events"][view["exact_final_test"] - 1]
            )
            result["gaps"] = [
                g
                for g in result["gaps"]
                if g.get("kind") != "final_tree_public_test_missing_or_failed"
            ]
            if not result["gaps"] and result["package_chain"].get("package_chain_ready"):
                result.update(
                    ready_to_submit=True,
                    state="READY_TO_SUBMIT",
                    next_actions=[{"actor": core.FINAL, "tool": "submit_integration"}],
                )
        result = delivery.supplement(self, result)
        proof = view.get("repair_verification")
        if proof and proof["status"] == "open" and not result.get("terminal"):
            result["ready_to_submit"] = False
            result["explicit_submission_available"] = False
            result["state"] = "REPAIR_VERIFICATION_OPEN"
            result["gaps"].append(dict(kind="repair_verification_open",requirement=proof["requirement"]))
            result["next_actions"] = [
                dict(actor=core.FINAL, tool="run_tests", purpose=proof["next_check"]),
                *[a for a in result.get("next_actions", []) if a.get("tool") not in {"complete_work","complete_evidence","submit_integration","run_tests"}],
            ]
        return result

    def _explain_failures(self, actor, tool, arguments, interface_profile):
        self._guard(actor, PROJECT)
        self._validate_arguments(tool, arguments)
        if tool == "submit_integration" and actor != core.FINAL:
            self.org_reject("Only the final integrator submits.", "not_final_integrator")
        if tool != "submit_integration":
            self._owned_leaf(actor, arguments["task_id"])
        identity = self.org_current_identity(actor)
        request = arguments["failure_disposition"]
        allowed = {
            g["id"]: g
            for g in regressions.pending(self, actor, identity, include_nodes=True)
            if not g["disposition"]
        }
        if not request["reason"].strip() or not set(request["groups"]) <= allowed.keys():
            self.org_reject(
                "Select current open groups and give a concrete public reason.",
                "invalid_failure_disposition",
            )
        seq = request.get("evidence_sequence")
        tests = self.audit_state()["tests"]
        evidence = tests.get(str(seq))
        if seq is not None and (not evidence or not core.same_source(evidence, identity)):
            self.org_reject(
                "Cite a real test on this exact source.", "invalid_disposition_evidence"
            )
        for group in (allowed[k] for k in request["groups"]):
            if group["classification"] == "regression":
                verified = {
                    c["requirement_id"]
                    for c in (evidence or {}).get("requirement_claims", [])
                    if c.get("oracle_verified") and evidence["execution_status"] == "PASSED"
                }
                for node, failed_at in group["node_sequences"].items():
                    if not (
                        verified
                        and seq > failed_at
                        and any(
                            c["requirement_id"] in verified
                            and c.get("matched_nodes", {}).get(node) in {"failed", "error"}
                            for c in tests[str(failed_at)]["requirement_claims"]
                        )
                    ):
                        self.org_reject(
                            "This case passed on the original tree. Rerun it, or cite verified evidence "
                            "for the same public requirement bound to each failed case.",
                            "regression_requires_evidence",
                        )
        entries = (
            self.audit_state()
            .setdefault("failure_dispositions", {})
            .setdefault(regressions.key(identity["source_reference"]), {})
        )
        entries.update(
            {
                k: dict(actor=actor, reason=request["reason"], evidence_sequence=seq)
                for k in request["groups"]
            }
        )
        try:
            return self._tool_project_action(
                actor,
                PROJECT,
                tool,
                {k: v for k, v in arguments.items() if k != "failure_disposition"},
                interface_profile,
            )
        except Exception:
            for k in request["groups"]:
                entries.pop(k, None)
            raise

    def _action_record_public_check(self, actor, project_id, **args):
        result = super()._action_record_public_check(actor, project_id, **args)
        event = self.state["software_events"][result["test_sequence"] - 1]
        receipt = self.test_receipt(event)
        files = self._bundle(actor, reference=event["source_reference"])[2]["files"]
        claim = receipt["requirement_claims"][-1]
        claim.update(
            checks.behavior_claim(
                event,
                files,
                claim,
                getattr(self, "public_requirements", {}),
                getattr(self, "review_risks", ()),
            )
        )
        receipt["behavior_evidence"] = claim["check_status"]
        receipt["semantic_status"] = (
            "VERIFIED_FOR_RECORDED_CLAIM"
            if any(c.get("oracle_verified") for c in receipt["requirement_claims"])
            else "UNVERIFIED"
        )
        return {
            **result,
            **{k: claim[k] for k in ("expectation_basis", "check_status", "matched_nodes")},
            "versioned_test": deepcopy(receipt),
        }

    def _request_link(self, actor, tool, args):
        response = super()._request_link(actor, tool, args)
        row = self.control()["channel_requests"][response["channel_request"]["id"]]
        body = args.get("body") or args.get("message") or ""
        if tool == "handoff_patch":
            pid, peer = args["patch_id"], args["to_member"]
            patch = self._patch(pid)
            review_missing = delivery.needs_address(self, patch, peer)
            if review_missing and row["status"] == "artifact_already_integrated":
                row["status"] = "pending"
            if (
                not review_missing
                and pid in self._bundle(peer)[2]["included_patch_ids"]
                and all(
                    patch[k] == self.org_current_identity(peer)[k]
                    for k in ("files_sha256", "entry_metadata_sha256")
                )
            ):
                row.update(status="artifact_already_integrated", content_id=sha(body))
                return dict(
                    channel_request=deepcopy(row),
                    artifact_already_integrated=True,
                    delivered=False,
                    next_action="The receiver already integrated this patch and has its content. Send any new note via root_goal.",
                )
        if (
            tool != "handoff_patch"
            and row.get("content_id") not in {None, sha(body)}
            and row["status"]
            in {
                "declined",
                "deferred",
            }
        ):
            row["status"] = "pending"
        row.update(routing_excerpt=notices.channel_excerpt(body), content_id=sha(body))
        self.audit_state().setdefault("channel_request_bodies", {})[row["id"]] = body
        response["channel_request"] = deepcopy(row)
        return response

    def _completed_file_contributions(self, actor, task):
        work = self.dynamic()["work"]
        if (
            task not in work
            or self._task(task)["owner"] != actor
            or work[task]["authors"]
            or work[task]["completion"]
        ):
            return []
        parts = [t for t, r in work.items() if r.get("related_task") == task]
        if not parts or not all(self._completion_current(t) for t in parts):
            return []
        included = self._bundle(actor)[2]["included_patch_ids"]
        patches = []
        for tid in parts:
            completion = work[tid]["completion"]
            if (
                completion.get("kind") != "code"
                or completion["patch_id"] not in included
                or not self._contribution_present(completion, actor)
            ):
                return []
            patches.append(completion["patch_id"])
        return sorted(set(patches))

    def _action_reopen_work(self, actor, project_id, task_id, reason):
        work = self.dynamic()["work"]
        paths = set(work.get(task_id, {}).get("file_scope", ()))
        if paths and any(
            t != task_id and not r["completion"] and paths.intersection(r.get("file_scope", ()))
            for t, r in work.items()
        ):
            self.org_reject(
                "These files are currently assigned to another package.", "file_scope_reserved"
            )
        return super()._action_reopen_work(actor, project_id, task_id, reason)

    def _tool_definitions(self, project_id):
        rows = super()._tool_definitions(project_id)
        return declarations(rows) if project_id == PROJECT else rows

    def _validate_arguments(self, tool, args):
        if tool == "send_message" and "order" in (args.get("work_product") or {}):
            # Only reached after _tool_project_action binds the public object to the native contract.
            params = next(
                t["parameters"] for t in super()._tool_definitions(PROJECT) if t["name"] == tool
            )
            Draft202012Validator(params).validate(args)
        else:
            super()._validate_arguments(tool, args)

    def assignment_ledger(self):
        return ledger(self)

    def assignment_target(self, source):
        if source in self.dynamic()["work"] or any(
            source in v["scope"] for v in self.dynamic()["work"].values()
        ):
            return {}
        for p in self._software()["patches"].values():
            if source in {p["patch_id"], source_key(p["source_reference"])}:
                return self.org_patch_identity(p["patch_id"])
        for actor in self.available_workers():
            art, ver = self._object(actor, PROJECT, alias=actor)
            if source == art["artifact_id"] + "/" + ver:
                return self.org_current_identity(actor)
        final = self.final_validation(core.FINAL)
        if source == final.get("tree_hash"):
            return self.org_current_identity(core.FINAL)
        return {}

    def _adoption_proof(self, actor, args):
        claim = args["adoption"]
        product = self.audit_state().get("products", {}).get(claim.get("product"))
        seq = claim.get("action_sequence")
        event = (
            self.state["software_events"][seq - 1]
            if type(seq) is int and 0 < seq <= len(self.state["software_events"])
            else {}
        )
        link = adoption_link(self, product, event) if product and event else None
        if (
            not link
            or actor != product["receiver"]
            or args["recipient"] != product["producer"]
            or args["task_id"] != product["task"]
        ):
            self.org_reject(
                "Acknowledge an addressed result with a subsequent action on its cited path or version.",
                "unrelated_product_use",
            )
        return {
            **claim,
            "actor": actor,
            "basis": link,
            "meaning": "Receiver claims use with a linked public action; causal impact unknown.",
        }

    def preflight_assignment(self, rt, state, candidate):
        from .software_assignment_policy import capability, usable

        if administrative(candidate["operations"]):
            return
        live = set(self.available_workers()) - set(rt.stopped) - set(rt.work_ended)
        future = set(live)
        for op in candidate["operations"]:
            if op["operation"] in {"JOIN", "RESUME"}:
                future.add(op["member"])
            if op["operation"] in {"RETIRE", "PAUSE"}:
                future.discard(op["member"])
        if not {candidate["producer"], candidate["consumer"]} <= future:
            self.org_reject(
                "A work assignment needs an active producer and receiver.", "inactive_assignment"
            )
        actor = candidate["producer"]
        current = {
            **state,
            "resources": rt.team_budget.snapshot(),
            "execution_access": {actor: capability(self, rt, actor)} if actor in live else {},
        }
        usable(current, candidate, state["assignment_decision"]["product"])

    def assignment_notice(self, actor, state, candidate, receipt):
        plan = state["assignment_decision"]["product"]
        if actor not in {candidate["producer"], candidate["consumer"]}:
            return None
        if administrative(candidate["operations"]):
            return "Organization duties updated " + compact(
                dict(graph_version=receipt["version_after"], changes=candidate["operations"])
            )
        package = next(
            (o.get("package") or o["task"] for o in candidate["operations"] if o.get("task")), None
        )
        first_args = {}
        if package and plan["first_tool"] in {"dynamic_status", "begin_work"}:
            first_args = {"task_id": package}
            if plan["first_tool"] == "dynamic_status":
                first_args["view"] = "package"
        return "Current work order " + compact(
            dict(
                assignment_id=state["decision_key"],
                graph_version=receipt["version_after"],
                producer=candidate["producer"],
                receiver=candidate["consumer"],
                source=plan["source"],
                first_action=plan["first_tool"],
                **({"first_arguments": first_args} if first_args else {}),
                expected=plan["expected"],
                use_if=plan["use_if"],
                check=plan["verification_input"],
                recheck=state["assignment_decision"]["reevaluate"],
                available_via="dynamic_status",
            )
        )

    def _action_dynamic_status(self, actor, project_id):
        data = super()._action_dynamic_status(actor, project_id)
        public = lifecycle.summarize(self, viewer=actor)
        data["work_lifecycle"] = {
            t: {
                "state": r["state"],
                "events": {k: v["event"] for k, v in r["milestones"].items()},
                "open_blockers": r["open_blockers"],
            }
            for t, r in public.items()
        }
        for request in data.get("channel_requests", []):
            if request["sender"] != actor:
                request.pop("routing_excerpt", None)
        artifact, version = self._object(actor, PROJECT, alias=actor)
        data["accessible_sources"] = {
            "own": {"object_id": artifact["artifact_id"], "version_id": version},
            "published_patches": patch_refs(self, actor),
        }
        data["writable_packages"] = {
            t: self.dynamic()["work"][t].get("file_scope") or "package scope"
            for t in self._editable_packages(actor)
        }
        data["peer_findings"] = findings.view(self, actor)
        data["assigned_products"] = [
            dict(
                assignment_id=k,
                work_package_ids=package_ids(j, self),
                receiver=j["decision"]["product"]["receiver"],
                expected=j["decision"]["product"]["expected"],
                since_sequence=j["after_sequence"],
            )
            for k, j in self.audit_state()["patch_journal"].items()
            if j.get("status") == "CHANGE"
            and j.get("expected", {}).get("producer") == actor
            and j.get("decision", {}).get("product")
        ]
        return data

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if project_id == PROJECT and tool == "send_message" and "work_disposition" in arguments:
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            return lifecycle.deliver_disposition(self, actor, arguments, interface_profile)
        if project_id != PROJECT:
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        if (
            tool in {"complete_work", "complete_evidence", "submit_integration"}
            and "failure_disposition" in arguments
        ):
            return self._explain_failures(actor, tool, arguments, interface_profile)
        finding_reply = None
        finding_args = arguments
        if tool == "send_message" and ("finding" in arguments or "finding_response" in arguments):
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            if (
                arguments.get("recipient") == core.OSA
                or not arguments.get("body")
                or any(k in arguments for k in ("work_product", "adoption", "organization_request"))
            ):
                self.org_reject(
                    "Send an ordinary addressed project message with the finding.",
                    "peer_finding_route",
                )
            if "finding_response" in arguments:
                finding_reply = findings.response(self, actor, arguments)
            arguments = {
                k: v for k, v in arguments.items() if k not in {"finding", "finding_response"}
            }
        if tool in scope.EDIT_TOOLS or tool in {"fix_patch", "record_public_check"}:
            self._guard(actor, project_id)
        scope.check_edit(self, actor, tool, arguments)
        if tool == "fix_patch" and isinstance(arguments.get("task_ids"), list):
            for tid in arguments["task_ids"]:
                if (
                    isinstance(tid, str)
                    and tid in self.dynamic()["work"]
                    and self._task(tid)["owner"] != actor
                ):
                    self.org_reject(
                        "Only the current owner can pin work for this package. Ask OSA for a file scope or send the owner your evidence.",
                        "dynamic_owner_required",
                        task_id=tid,
                        owner=self._task(tid)["owner"],
                    )
        if (
            tool == "record_public_check"
            and arguments.get("requirement_id") not in self.dynamic()["requirements"]
        ):
            self.org_reject(
                "Select a public requirement ID from this task.",
                "unknown_public_requirement",
                available=self.dynamic()["requirements"],
            )
        if tool in {"complete_work", "submit_integration"} and not arguments.get("patch_id"):
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            tids = (
                [arguments["task_id"]]
                if tool == "complete_work"
                else (
                    [t for t in self.dynamic()["work"] if self._task(t)["owner"] == actor]
                    if actor == core.FINAL
                    else []
                )
            )
            for tid in tids:
                adopted = self._completed_file_contributions(actor, tid)
                if not adopted:
                    continue
                self._fresh_test(actor, self.org_current_identity(actor), [tid], must_pass=True)
                pinned = self._fixed_for(
                    actor, [tid], "Pin the tested integration of " + ", ".join(adopted)
                )
                completed = self._action_complete_work(actor, project_id, tid, pinned)
                self.dynamic()["work"][tid]["completion"]["integrated_file_contributions"] = adopted
                if tool == "complete_work":
                    return {**completed, "integrated_file_contributions": adopted}
        if (
            tool == "send_message"
            and (req := arguments.get("organization_request"))
            and "file_scope" in req
        ):
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            assignment = req["file_scope"]
            if problem := scope.scope_conflict(
                self, arguments.get("task_id"), assignment["worker"], assignment["paths"]
            ):
                self.org_reject(problem, "unavailable_file_scope")
        if tool == "send_message" and "adoption" in arguments and "work_product" not in arguments:
            self._guard(actor, project_id)
            claim = arguments["adoption"]
            if isinstance(claim, dict):
                stored = self.audit_state().get("products", {}).get(claim.get("product"))
                if stored and (actor, arguments.get("recipient"), arguments.get("task_id")) == (
                    stored["receiver"],
                    stored["producer"],
                    stored["task"],
                ):
                    previous = next(
                        (
                            a
                            for a in stored["adoptions"]
                            if a["action_sequence"] == claim.get("action_sequence")
                        ),
                        None,
                    )
                    if previous:
                        return dict(
                            work_product_id=stored["id"], already_acknowledged=previous["sequence"]
                        )
        if (
            tool in {"read_file", "list_files", "search_repository", "search_file", "locate_work"}
            and "patch_id" in arguments
        ):
            self._guard(actor, project_id)
            patches = patch_refs(self, actor)
            if not isinstance(arguments["patch_id"], str) or arguments["patch_id"] not in patches:
                self.org_reject(
                    "Omit patch_id for your workspace, or choose an accessible published ID.",
                    "inaccessible_source",
                    published_patch_ids=sorted(patches),
                )
        if tool != "send_message" or "work_product" not in arguments:
            result = super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
            if tool in {"run_tests", "run_patch_review_tests", "read_test_result"} and result.get(
                "report_id"
            ):
                report = self._software()["test_reports"][result["report_id"]]
                seq = report["event_identity"]["test_event_sequence"]
                row = self.audit_state()["tests"].get(str(seq), {})
                if guidance := regressions.public_test_design_feedback(row):
                    result["public_check_on_two_versions"] = guidance
                if tool in {"run_tests","run_patch_review_tests"} and getattr(self, "repair_verification_goal", None):
                    result["repair_verification"] = self.repair_verification(actor, row)
                elif tool in {"run_tests", "run_patch_review_tests"} and row:
                    public_evidence = repair.public_assessment(self.audit_state()["tests"].values(), row["tree_hash"])
                    if public_evidence:
                        result["public_repair_evidence"] = public_evidence
                if row.get("public_failure_summary"):
                    result["diagnostic_summary"] = regressions.owner_feedback(
                        report, row["public_failure_summary"]
                    )
            if tool in scope.EDIT_TOOLS or tool == "integrate_patch":
                findings.changed_version(self, actor)
            if tool == "send_message":
                scope.coordination(self, actor, arguments, result)
                req = result.get("strategy_request")
                if req and not req.get("file_scope"):
                    files = scope.file_request(self, req)
                    if files:
                        worker, paths = files
                        match = {"worker": worker, "paths": paths}
                        self.audit_state()["requests"][req["id"]]["file_scope"] = match
                        req["file_scope"] = match
                    elif arguments.get("organization_request"):
                        req["file_scope_guidance"] = (
                            "If you seek edit rights, specify file_scope.worker and exact repository-relative paths."
                        )
                if result.get("message_sequence"):
                    if finding_reply:
                        item, disposition = finding_reply
                        item.update(status=disposition["status"], resolution=disposition)
                        result["finding_response"] = {"sequence": item["sequence"], **disposition}
                    else:
                        findings.record(self, actor, finding_args, result)
            return result
        self._guard(actor, project_id)
        product = arguments["work_product"]
        choice = next(
            (
                c
                for c in assignment_choices(self, actor)
                if c["receiver"] == arguments.get("recipient")
                and c["task"] == arguments.get("task_id", c["task"])
                and Draft202012Validator(result_spec(c)).is_valid(product)
            ),
            None,
        )
        if choice is None:
            self.org_reject(
                "Use your current assignment and one exact-version post-assignment receipt. Use dynamic_status for the current objects.",
                "invalid_assignment_reference",
            )
        native = dict(
            arguments,
            task_id=choice["task"],
            work_product=dict(
                order=choice["order"],
                requirement=product["requirement_id"],
                evidence_sequences=product["new_evidence_sequences"],
            ),
        )
        result = super()._tool_project_action(actor, project_id, tool, native, interface_profile)
        pid = result.get("work_product_id")
        if pid:
            stored = self.audit_state()["products"][pid]
            if stored["order"] == choice["order"]:
                stored.setdefault(
                    "background_evidence_sequences",
                    product.get("background_evidence_sequences", []),
                )
        return result

    def _product_proof(self, actor, args):
        # The current contract has already reconciled the actor, scope, source and order time.
        p = args["work_product"]
        j = self.audit_state()["patch_journal"][p["order"]]
        seqs = set(p["evidence_sequences"])
        events = [e for e in self.state["software_events"] if e["sequence"] in seqs]
        ref = reference(events[0])
        plan = j["decision"]["product"]
        proofs = [
            r["test_sequence"]
            for r in self.audit_state()["tests"].values()
            if r["worker_id"] == actor
            and r["source_reference"] == ref
            and r["execution_status"] == "PASSED"
            and r["test_sequence"] > j["after_sequence"]
            and any(
                c.get("oracle_verified")
                and c["requirement_id"] == p["requirement"]
                and c["public_input"] == plan["verification_input"]
                and c["expected_result"] == plan["expected"]
                for c in r["requirement_claims"]
            )
        ]
        return dict(
            **deepcopy(p),
            source_reference=deepcopy(ref),
            producer=actor,
            receiver=args["recipient"],
            task=args["task_id"],
            validated=bool(proofs),
            verification_sequences=proofs,
            kind=plan["kind"],
            evidence_classes=sorted({evidence_class(e) for e in events}),
            evidence_keys=sorted({event_key(e) for e in events}),
        )


def ledger(world):
    """Recover outcome from durable events on demand, including verification received after publication."""
    data = world.audit_state()
    events = {e["sequence"]: e for e in world.state["software_events"]}
    rows = []
    for key, j in data["patch_journal"].items():
        if j["status"] != "CHANGE" or not j.get("decision", {}).get("product"):
            continue
        plan = j["decision"]["product"]
        row = dict(
            assignment_id=key,
            producer_id=j["expected"]["producer"],
            receiver_id=plan["receiver"],
            work_package_ids=package_ids(j, world),
            after_sequence=j["after_sequence"],
            graph_from=j["patch"]["base_graph_version"],
            graph_to=j["patch"]["target_graph_version"],
            expected=plan["expected"],
            artifacts=[],
        )
        row["administrative_change"] = administrative(j["patch"]["operations"])
        if j.get("released_at"):
            row["released_at"] = j["released_at"]
        for pid, p in data.get("products", {}).items():
            if p["order"] != key:
                continue
            refs = p["source_reference"]
            evidence_ids = p["evidence_sequences"]
            uses = [
                dict(
                    action=a["action_sequence"], acknowledgement=a["sequence"], basis=a.get("basis")
                )
                for a in p["adoptions"]
            ]
            proofs = {}
            for r in data["tests"].values():
                seq = r["test_sequence"]
                if (
                    seq <= j["after_sequence"]
                    or r["execution_status"] != "PASSED"
                    or not any(
                        c.get("oracle_verified")
                        and c["requirement_id"] == p["requirement"]
                        and c["public_input"] == plan["verification_input"]
                        and c["expected_result"] == plan["expected"]
                        for c in r["requirement_claims"]
                    )
                ):
                    continue
                if r["source_reference"] == refs:
                    proofs[seq] = "tested_product_source"
                elif r["worker_id"] == p["receiver"] and any(
                    a["action"] <= seq and reference(events[a["action"]]) == r["source_reference"]
                    for a in uses
                ):
                    proofs[seq] = "tested_receiver_adoption_version"
            row["artifacts"].append(
                dict(
                    artifact_id=pid,
                    work_package_id=p["task"],
                    requirement_ids=[p["requirement"]],
                    source_version=refs,
                    new_evidence_sequences=evidence_ids,
                    classes=sorted(
                        {evidence_class(events[n]) or "historical" for n in evidence_ids}
                    ),
                    background_evidence_sequences=p.get("background_evidence_sequences", []),
                    first_evidence_at=min(evidence_ids),
                    last_evidence_at=max(evidence_ids),
                    created_at=p["delivery_sequence"],
                    delivered_at=p["delivery_sequence"],
                    adoptions=uses,
                    verification_ids=sorted(proofs),
                    verification_basis=proofs,
                    outcome="adopted" if uses else "delivered",
                )
            )
        rows.append(lifecycle.archive_product(world, row, event_key))
    return rows


def install(prepared, owner):
    world = core.install(prepared, owner)
    world.__class__ = World
    world.presenting_material = {}
    owner.membership_profile = Profile(True)
    return world


def worker_view(raw, actor, role, version, history, world, runtime):
    shown, meta = core.worker_view(raw, actor, role, version, history, world, runtime)
    if role == "worker":
        restrict_tools(shown["tools"], world, actor)
        notices.present(world, actor, shown, meta, raw, runtime)
        stabilize(raw, shown, meta, actor)
        focused = None if meta.get("signing_window_offered") else concrete_view(focus.offer(world, actor, shown), world, actor)
        if focused:
            shown, marker = focused
            # The short authored-test view contains its own public sources, not the ordinary snapshot/messages.
            meta["focused_public_test"] = marker
            meta["items"] = []
            meta["snapshots"] = []
            meta["addressed_material_in_request"] = {}
            world.presenting_material.pop(actor, None)
        meta["work_contract_revision"] = VERSION
        meta["shown_wire"] = identity(shown)
    return shown, meta


class Execution(core.Execution):
    __init__ = clone_function(
        core.Execution.__init__, {**core.Execution.__init__.__globals__, "worker_view": worker_view}
    )

    def post(self, route, payload):
        physical = (
            route == "/chat/completions"
            and payload.get("usage_id") == "agent"
            and payload.get("wire", {}).get("tools")
            and self.runtime
        )
        if physical:
            self.runtime.prepared.world.presenting_material.pop(payload["member_id"], None)
        response = super().post(route, payload)
        if physical and response.get("choices"):
            from .storage import read_json

            w = self.runtime.prepared.world
            member = payload["member_id"]
            manifest = read_json(
                self.folder
                / "worker"
                / identity([payload["team_slot_id"], member, payload["request_id"]])
                / "manifest.json"
            )
            if marker := manifest.get("focused_public_test"):
                response = focus.record(w, marker, response, payload["request_id"])
            exposure = getattr(w, "confirmed_work_exposure", {})
            seen = exposure.setdefault(member, {"read": set(), "messages": set()})
            seen["read"].update(
                r["sequence"]
                for r in manifest["visibility"]["successful_readbacks_present"]
                if r["tool"] == "read_work_event" and type(r.get("sequence")) is int
            )
            seen["messages"].update(w.presenting_material.get(member, {}).get("messages", []))
            w.confirmed_work_exposure = exposure
            notices.acknowledge(
                self.runtime.prepared.world, payload["member_id"], payload["request_id"]
            )
        return response
