"""Versioned work orders for the managed coding team, backed by native events and permissions."""

from copy import deepcopy
from collections import defaultdict

from jsonschema import Draft202012Validator
from . import software_evidence_v262 as core
from . import software_work_scope as scope
from . import software_work_notices as notices
from . import software_work_test_evidence as checks
from . import software_peer_findings as findings
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function
from .software_graph_controller_v228 import PROJECT
from .software_organization_patch_v247 import sha
from .software_public_test_history import root_pytest_nodes, failure_details
from .software_stable_history_reference import stabilize
from .software_graph_execution_v230 import CALL_BOUND

VERSION = "assignment-contract-v269"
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
            scope = w.dynamic()["work"][task]["scope"]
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
    def signer_need(self):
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

    def closing_tree(self):
        key = self.signer_need()
        previous = getattr(self, "_closing_turn", None)
        if key and (
            not previous
            or previous[0] != key
            or previous[1] == self.roles[core.FINAL]["opportunities"]
        ):
            return key
        return None

    def select_next(self):
        tree = self.closing_tree()
        if tree:
            actor = core.FINAL
            self._closing_turn = (tree, self.roles[actor]["opportunities"])
            self.waiting.pop(actor, None)
            self._selected = self.schedule.choose({actor})
            self.cursor = self.labels.index(actor)
            self.organization_blocked = False
            return deepcopy(self._selected)
        return super().select_next()

    def strategy_allowance(self):
        available = self.team_budget.snapshot()["available_tokens"]
        return max(0, available - CALL_BOUND) if self.signer_need() else available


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
        if w._artifact_current(w._patch(pid)) and w._review_scopes(actor, w._patch(pid))
    }
    opened = {
        pid
        for pid, view in w.dynamic().get("review_views", {}).get(actor, {}).items()
        if pid in reviewable and view["identity"] == w.org_patch_identity(pid)
    }
    if not opened:
        tools[:] = [r for r in tools if r.get("function", r)["name"] != "run_patch_review_tests"]
    if not any(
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
        if name in {"open_patch_review", "run_patch_review_tests"}:
            props["patch_id"] = {
                **props["patch_id"],
                **enum(opened if name == "run_patch_review_tests" else reviewable),
            }
        bind_patch_parameter(fn, patches)
        if name != "send_message":
            continue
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

    def restore_evidence(self):
        audit = self.audit_state()
        known = audit["tests"]
        migrate = any("named_outcomes_digest" not in row for row in known.values())
        super().restore_evidence()
        if migrate:
            # Rebuild same-tree outstanding cases in execution order when upgrading an older checkpoint.
            self.audit_state()["failed_public_cases"] = {}
            for event in self.state["software_events"]:
                if event.get("kind") == "test" and event.get("executed"):
                    known[str(event["sequence"])].pop("executed_case_count", None)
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
        if "executed_case_count" not in receipt:
            files = self._bundle(event["actor_id"], reference=event["source_reference"])[2]["files"]
            nodes = checks.node_outcomes(event, files)
            errors = failure_details(event, nodes)
            receipt.update(
                executed_case_count=len(nodes),
                selected_files=checks.paths_for(event, files, nodes),
                case_evidence="named_cases" if nodes else "selection_and_counts_only",
                behavior_evidence=receipt.get("behavior_evidence")
                or ("recorded_claim" if receipt["requirement_claims"] else "no_bound_check"),
                named_outcomes_digest=sha(sorted(nodes.items())) if nodes else None,
                named_failures=[dict(node=n, **d) for n, d in list(errors.items())[:4]],
            )
            if not hasattr(self, "_assignment_baseline_hash"):
                base = self._bundle(event["actor_id"], baseline=True)[2]
                self._assignment_baseline_hash = core.tree_manifest(
                    base["files"], base["entry_metadata"]
                )["tree_sha256"]
            receipt["on_baseline_content"] = receipt["tree_hash"] == self._assignment_baseline_hash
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

    def final_validation(self, actor, detailed=False):
        view = super().final_validation(actor, detailed=detailed)
        failures = self.audit_state().get("failed_public_cases", {}).get(view.get("tree_hash"), {})
        if failures:
            view["still_failing_public_cases"] = {
                "count": len(failures),
                "examples": list(failures.items())[:5],
            }
        return view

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
        if row.get("content_id") not in {None, sha(body)} and row["status"] in {
            "declined",
            "deferred",
        }:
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
        if project_id != PROJECT:
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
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
        rows.append(row)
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
        notices.present(world, actor, shown, meta)
        stabilize(raw, shown, meta, actor)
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
            notices.acknowledge(
                self.runtime.prepared.world, payload["member_id"], payload["request_id"]
            )
        return response
