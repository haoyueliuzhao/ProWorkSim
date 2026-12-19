"""Content-addressed public test receipts and explicit candidate readiness for managed teams."""

from copy import deepcopy
from pathlib import PurePosixPath
from . import software_coding_workflow as previous
from . import software_workflow_v261 as workflow
from .software_organization_patch_v247 import sha
from .repository_sources_v054 import tree_manifest
from .software_graph_controller_v228 import PROJECT

OSA = "organization_strategy"
FINAL = "member_001"
IDENTITY = ("source_reference", "files_sha256", "entry_metadata_sha256")
RISK_KINDS = {"independent_review", "integration", "counterexample"}


def same_source(event, identity):
    return all(identity.get(k) is not None and event.get(k) == identity[k] for k in IDENTITY)


def configure_risks(world, task):
    declared = task.get("review_risks", [])
    requirements = {r["id"]: r["exact_public_quote"] for r in task["requirements"]}
    for r in declared:
        if (
            r["kind"] not in RISK_KINDS
            or not r.get("quote")
            or r["quote"] not in requirements.get(r["requirement"], "")
        ):
            raise ValueError("A risk rule must bind a public requirement before generation")
        if r["kind"] == "counterexample" and any(
            not isinstance(r.get(k), str) or not r[k].strip() or r[k] not in r["quote"]
            for k in ("input", "expected")
        ):
            raise ValueError(
                "A required behavioral oracle needs its public input and expected result"
            )
        if r["kind"] == "integration":
            nodes = r.get("test_nodes")
            if (
                not isinstance(nodes, list)
                or not nodes
                or any(
                    not isinstance(node, str)
                    or "::" not in node
                    or not node.partition("::")[0].strip()
                    or not node.rsplit("::", 1)[-1].strip()
                    or PurePosixPath(node.partition("::")[0]).is_absolute()
                    or ".." in PurePosixPath(node.partition("::")[0]).parts
                    for node in nodes
                )
            ):
                raise ValueError(
                    "A scoped integration risk needs named public tests before generation"
                )
    world.review_risks = deepcopy(declared)
    world.public_requirements = requirements
    from .software_repair_verification import objective

    world.repair_verification_goal = objective(task)


def definitions(rows):
    rows = deepcopy(rows)
    for row in rows:
        tool = row.get("function", row)
        if tool["name"] == "send_message":
            spec = tool["parameters"]
            spec["properties"]["recipient"]["enum"].append(OSA)
            spec["properties"]["organization_request"] = {
                "type": "object",
                "properties": {
                    k: {"type": "string", "minLength": 1, "maxLength": 600}
                    for k in ("blocker", "needed_change", "expected_product")
                },
                "required": ["blocker", "needed_change", "expected_product"],
                "additionalProperties": False,
            }
            spec["properties"]["work_product"] = {
                "type": "object",
                "properties": {
                    "order": {"type": "string", "minLength": 1},
                    "requirement": {"type": "string", "minLength": 1},
                    "evidence_sequences": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 8,
                        "uniqueItems": True,
                        "items": {"type": "integer", "minimum": 1},
                    },
                },
                "required": ["order", "requirement", "evidence_sequences"],
                "additionalProperties": False,
            }
            spec["properties"]["adoption"] = {
                "type": "object",
                "properties": {
                    "product": {"type": "string", "minLength": 1},
                    "action_sequence": {"type": "integer", "minimum": 1},
                },
                "required": ["product", "action_sequence"],
                "additionalProperties": False,
            }
            spec["required"] = ["task_id", "recipient"]
            tool["description"] += (
                " To request an organization change use recipient organization_strategy, task_id and organization_request. An optional body is a public note. The strategist decides. A peer message requires body."
            )
    return rows


class Profile(workflow.Profile):
    def wire_tools(self):
        return definitions(super().wire_tools())


class World(previous.World):
    def _tool_definitions(self, project_id):
        rows = super()._tool_definitions(project_id)
        return definitions(rows) if project_id == PROJECT else rows

    def audit_state(self):
        return self.control().setdefault(
            "contract_v262", {"tests": {}, "tree_hashes": {}, "requests": {}, "patch_journal": {}}
        )

    def restore_evidence(self):
        known = self.audit_state()["tests"]
        for event in self.state["software_events"]:
            if (
                event["kind"] != "test"
                or not event.get("executed")
                or str(event["sequence"]) in known
            ):
                continue
            row = self.test_receipt(event)
            # The restored active-work pointer may be newer than this test. Record only observed bindings.
            row.update(work_packages=[], work_epochs={}, restored_from_prefix=True)
        for claim in self._software().get("navigation_v221", {}).get("checks", []):
            receipt = known.get(str(claim["test_sequence"]))
            if receipt and not any(
                c["binding_sequence"] == claim["binding_sequence"]
                for c in receipt["requirement_claims"]
            ):
                receipt["requirement_claims"].append(
                    {
                        k: claim[k]
                        for k in (
                            "requirement_id",
                            "public_input",
                            "expected_result",
                            "check_path",
                            "binding_sequence",
                        )
                    }
                )

    def _tree_hash(self, actor, value):
        key = sha([value["files_sha256"], value["entry_metadata_sha256"]])
        hashes = self.audit_state()["tree_hashes"]
        if not hasattr(self, "_content_manifest_hashes"):
            self._content_manifest_hashes = {}
        if key in self._content_manifest_hashes:
            return self._content_manifest_hashes[key]
        if key not in hashes:
            _, _, bundle = self._bundle(actor, reference=value["source_reference"])
            hashes[key] = tree_manifest(bundle["files"], bundle["entry_metadata"])["tree_sha256"]
        self._content_manifest_hashes[key] = hashes[key]
        return hashes[key]

    def test_receipt(self, event, patch_id=None, report=None):
        actor = event["actor_id"]
        seq = event["sequence"]
        data = self.audit_state()
        existing = data["tests"].get(str(seq))
        if existing:
            return existing
        ex = event.get("public_execution", {}).get("execution", {})
        tree = self._tree_hash(actor, event)
        measured = ex.get("input_tree_sha256")
        if measured is not None and measured != tree:
            self.org_reject(
                "The public test runner and tested source disagree on tree identity.",
                "test_tree_mismatch",
            )
        public_patch = self._software()["patches"].get(patch_id)
        if public_patch and not same_source(public_patch, event):
            self.org_reject("The test does not match the addressed patch.", "test_patch_mismatch")
        # A workspace test before publication has no patch ID. Publication can later join it by exact identity.
        scopes = sorted(public_patch["task_snapshots"]) if public_patch else []
        active = self.dynamic()["active_work"].get(actor)
        if not scopes and active:
            scopes = [active]
        good = event.get("executed") is True and ex.get("command_executed", True) is True
        row = dict(
            worker_id=actor,
            work_packages=scopes,
            work_epochs={t: self.epoch(t) for t in scopes},
            requirement_claims=[],
            source_reference=deepcopy(event["source_reference"]),
            files_sha256=event["files_sha256"],
            entry_metadata_sha256=event["entry_metadata_sha256"],
            tree_hash=tree,
            patch_id=patch_id,
            patch_hash=self.patch_hash(public_patch) if public_patch else None,
            test_sequence=seq,
            test_id=(report or {}).get("report_id") or event["operation_id"],
            test_command=deepcopy(ex.get("argv")),
            selection=deepcopy(event.get("public_test_selection")),
            observed={
                "returncode": ex.get("returncode"),
                "counts": ex.get("counts"),
                "stdout_sha256": ex.get("stdout_sha256"),
            },
            execution_status=("PASSED" if event["passed"] else "FAILED")
            if good
            else "NOT_EXECUTED",
            semantic_status="UNVERIFIED",
        )
        data["tests"][str(seq)] = row
        return row

    def _integration_coverage(self, current, risk):
        """Use the latest observed outcome for each named node on the exact integrated version."""
        needed = set(risk["test_nodes"])
        seen = {}
        receipts = self.audit_state()["tests"]
        for event in self.state["software_events"]:
            if event.get("kind") != "test":
                continue
            receipt = receipts.get(str(event["sequence"]))
            if (
                not receipt
                or not same_source(receipt, current)
                or receipt["execution_status"] == "NOT_EXECUTED"
            ):
                continue
            if any(self.epoch(t) != n for t, n in receipt["work_epochs"].items()):
                continue
            for group in event.get("groups", {}).values():
                for test in group.get("tests", []):
                    node = test.get("test_id")
                    if node in needed:
                        passed = (
                            test.get("passed") is True
                            and not test.get("skipped")
                            and test.get("outcome", "passed") in {"passed", "pass"}
                        )
                        seen[node] = {"passed": passed, "sequence": event["sequence"]}
        return {
            "checks": seen,
            "missing": sorted(n for n in needed if not seen.get(n, {}).get("passed")),
        }

    def patch_hash(self, patch):
        # Covers modes, additions/deletions and binaries through both content digests.
        return sha(
            [
                patch["base_reference"],
                patch["files_sha256"],
                patch["entry_metadata_sha256"],
                patch["diff_sha256"],
                patch["task_snapshots"],
                self.dynamic()["artifact_epochs"].get(patch["patch_id"], {}),
            ]
        )

    def _action_record_public_check(self, actor, project_id, **args):
        result = super()._action_record_public_check(actor, project_id, **args)
        seq = result["test_sequence"]
        event = next(e for e in self.state["software_events"] if e["sequence"] == seq)
        receipt = self.test_receipt(event)
        claim = {
            k: result[k]
            for k in (
                "requirement_id",
                "public_input",
                "expected_result",
                "check_path",
                "binding_sequence",
            )
        }
        from .software_osa_primary_v256_6 import literal, exact_assertion

        for risk in getattr(self, "review_risks", ()):
            if (
                risk["kind"] != "counterexample"
                or risk["requirement"] != claim["requirement_id"]
                or risk["input"] != claim["public_input"]
                or risk["expected"] != claim["expected_result"]
            ):
                continue
            _, _, bundle = self._bundle(actor, reference=receipt["source_reference"])
            wanted = literal(risk["expected"])
            for group in event.get("groups", {}).values():
                for test in group.get("tests", []):
                    path, sep, node = test.get("test_id", "").partition("::")
                    if (
                        sep
                        and path == claim["check_path"]
                        and wanted is not None
                        and test.get("passed") is True
                        and receipt["execution_status"] == "PASSED"
                        and exact_assertion(bundle["files"][path], node, risk["input"], wanted)
                    ):
                        claim["oracle_verified"] = True
        receipt["requirement_claims"].append(claim)
        if claim.get("oracle_verified"):
            receipt["semantic_status"] = "VERIFIED_FOR_RECORDED_CLAIM"
        return {**result, "versioned_test": deepcopy(receipt)}

    def _review_needed(self, tid):
        scope = self.dynamic()["work"][tid]["scope"]
        risks = getattr(self, "review_risks", ())
        return super()._review_needed(tid) or any(
            r["kind"] in ("independent_review", "counterexample") and r["requirement"] in scope
            for r in risks
        )

    def _review_scopes(self, actor, patch):
        scopes = super()._review_scopes(actor, patch)
        if actor != patch["author"] and self._handoff_to(patch, actor):
            for tid in patch["task_snapshots"]:
                w = self.dynamic()["work"][tid]
                if self._review_needed(tid) and not w["reviewer"] and actor not in w["authors"]:
                    scopes[tid] = "addressed_independent_contribution"
        return scopes

    def _review_for_completion(self, tid):
        w = self.dynamic()["work"][tid]
        c = w["completion"]
        if (
            self._review_needed(tid)
            and not w["reviewer"]
            and c
            and c.get("kind") == "code"
            and self._completion_current(tid)
        ):
            p = self._patch(c["patch_id"])
            row = next(
                (
                    r
                    for r in reversed(self.org_state()["reviews"])
                    if r["patch_id"] == p["patch_id"]
                    and r["actor_id"] not in w["authors"]
                    and tid in r.get("reviewed_tasks", {})
                ),
                None,
            )
            return row if self._decision_is_current(row, p) else None
        return super()._review_for_completion(tid)

    def _action_delivery_checklist(self, actor, project_id):
        out = super()._action_delivery_checklist(actor, project_id)
        risks = getattr(self, "review_risks", ())
        for p in out["packages"]:
            missing = p["missing"]
            if "assign_verification" in missing and not p["reviewer"]:
                missing.remove("assign_verification")
                if self._review_needed(p["task_id"]) and not self._review_for_completion(
                    p["task_id"]
                ):
                    if "independent_current_review" not in missing:
                        missing.append("independent_current_review")
            for risk in risks:
                if risk["requirement"] not in p["scope"]:
                    continue
                identity = self.org_current_identity(FINAL)
                if risk["kind"] == "integration":
                    coverage = self._integration_coverage(identity, risk)
                    p.setdefault("public_integration_checks", {})[risk["requirement"]] = coverage
                    if coverage["missing"]:
                        missing.append("scoped_integration_test")
                    continue
                if risk["kind"] != "counterexample":
                    continue
                authors = self.dynamic()["work"][p["task_id"]]["authors"]
                # A member claim alone cannot close a contractually required behavioral counterexample.
                match = any(
                    r["worker_id"] not in authors
                    and same_source(r, identity)
                    and r["execution_status"] == "PASSED"
                    and any(
                        c["requirement_id"] == risk["requirement"]
                        and c["public_input"] == risk["input"]
                        and c["expected_result"] == risk["expected"]
                        and c.get("oracle_verified")
                        for c in r["requirement_claims"]
                    )
                    for r in self.audit_state()["tests"].values()
                )
                if not match:
                    missing.append("independent_requirement_counterexample")
        out["package_chain_ready"] = all(not p["missing"] for p in out["packages"])
        return out

    def final_validation(self, actor, *, detailed=False):
        current = self.org_current_identity(FINAL)
        patches = [
            p
            for p in self._software()["patches"].values()
            if same_source(p, current) and self._artifact_current(p)
        ]
        receipts = list(self.audit_state()["tests"].values())
        applicable = [
            r
            for r in receipts
            if same_source(r, current)
            and r["execution_status"] != "NOT_EXECUTED"
            and all(self.epoch(t) == n for t, n in r["work_epochs"].items())
        ]
        own = [r for r in applicable if r["worker_id"] == FINAL]
        old_own = [r for r in receipts if r["worker_id"] == actor and not same_source(r, current)]
        terminal = self.protocol().get("terminal")
        passed = bool(own and own[-1]["execution_status"] == "PASSED")
        effective = next((p for p in reversed(patches) if p["author"] == FINAL), None)
        tree = self._tree_hash(FINAL, current)
        view = dict(
            target_member=FINAL,
            source_reference=current["source_reference"],
            files_sha256=current["files_sha256"],
            entry_metadata_sha256=current["entry_metadata_sha256"],
            tree_hash=tree,
            patch_id=effective["patch_id"] if effective else None,
            patch_hash=self.patch_hash(effective) if effective else None,
            stage="SUBMITTED"
            if terminal == "DELIVERED"
            else "TESTED_ON_FINAL_TREE"
            if passed
            else "PATCH_FIXED"
            if effective
            else "CANDIDATE_CREATED",
            exact_final_test=own[-1]["test_sequence"] if passed else None,
            exact_peer_test_sequences=[
                r["test_sequence"] for r in applicable if r["worker_id"] != FINAL
            ],
            semantic_status="UNVERIFIED",
            stale_own_test_count=len(old_own),
        )
        verified = sorted(
            {
                c["requirement_id"]
                for r in applicable
                if r["execution_status"] == "PASSED"
                for c in r["requirement_claims"]
                if c.get("oracle_verified")
            }
        )
        if verified:
            view["verified_requirement_claims"] = verified
            view["semantic_status"] = "VERIFIED_FOR_RECORDED_CLAIMS"
        if detailed:
            view["own_recent_tests"] = [
                {
                    k: r[k]
                    for k in (
                        "test_sequence",
                        "tree_hash",
                        "patch_id",
                        "source_reference",
                        "execution_status",
                    )
                }
                for r in receipts
                if r["worker_id"] == actor
            ][-5:]
        return view

    def _action_delivery_readiness(self, actor, project_id):
        out = super()._action_delivery_readiness(actor, project_id)
        out["final_validation"] = self.final_validation(actor)
        return out

    def _action_dynamic_status(self, actor, project_id):
        out = super()._action_dynamic_status(actor, project_id)
        out["candidate_validation"] = self.final_validation(actor, detailed=True)
        out["strategy_requests"] = [
            deepcopy(r) for r in self.audit_state()["requests"].values() if r["sender"] == actor
        ]
        return out

    def _action_submit_integration(self, actor, project_id, message=""):
        if actor == FINAL:
            # Existing immutable prefix tests can be used only when the native gate resolves this exact identity.
            target = self.org_current_identity(actor)
            event = self._fresh_test(actor, target, [], must_pass=True)
            receipt = self.test_receipt(event)
            if receipt["execution_status"] != "PASSED" or receipt["tree_hash"] != self._tree_hash(
                actor, target
            ):
                self.org_reject(
                    "Run a public check on the current integrated tree.", "final_test_required"
                )
        out = super()._action_submit_integration(actor, project_id, message)
        if out.get("delivery_id"):
            view = self.final_validation(actor)
            if (
                not view["exact_final_test"]
                or not view["patch_hash"]
                or view["source_reference"] != out["source_reference"]
            ):
                raise ValueError("Submission lost its fixed version or exact public test")
            out["final_validation"] = view
            self.audit_state()["delivery"] = deepcopy(view)
        return out

    def _product_proof(self, actor, args):
        v = args["work_product"]
        j = self.audit_state()["patch_journal"].get(v["order"], {})
        d = j.get("decision", {}).get("product", {})
        if (
            j.get("status") != "CHANGE"
            or d.get("receiver") != args["recipient"]
            or j["expected"]["producer"] != actor
            or v["requirement"]
            not in self.dynamic()["work"].get(args["task_id"], {}).get("scope", [])
        ):
            self.org_reject(
                "Send a product against your own actual assignment and requirement.",
                "unbound_product",
            )
        events = {e["sequence"]: e for e in self.state["software_events"]}
        rows = [events.get(n, {}) for n in v["evidence_sequences"]]
        if not all(
            e.get("actor_id") == actor
            and e["sequence"] > j["after_sequence"]
            and e["kind"]
            in (
                "test",
                "patch_fixed",
                "navigation_v221:public_check_bound",
                "navigation_v221:located",
                "organization_v141:candidate_reviewed",
            )
            for e in rows
        ):
            self.org_reject(
                "Cite your own post-assignment test, finding, review or fixed artifact.",
                "unbound_product_evidence",
            )
        refs = [
            e.get("source_reference") or (e.get("identity") or {}).get("source_reference")
            for e in rows
        ]
        if not refs[0] or any(x != refs[0] for x in refs):
            self.org_reject("Bind evidence for a single version.", "mixed_product_versions")
        validated = any(
            c.get("oracle_verified")
            and c["requirement_id"] == v["requirement"]
            and c["public_input"] == d["verification_input"]
            and c["expected_result"] == d["expected"]
            for r in self.audit_state()["tests"].values()
            if r["worker_id"] == actor and r["source_reference"] == refs[0]
            for c in r["requirement_claims"]
        )
        return {
            **deepcopy(v),
            "source_reference": refs[0],
            "producer": actor,
            "receiver": args["recipient"],
            "task": args["task_id"],
            "validated": validated,
            "kind": d["kind"],
        }

    def _adoption_proof(self, actor, args):
        v = args["adoption"]
        p = self.audit_state().get("products", {}).get(v["product"])
        e = next(
            (e for e in self.state["software_events"] if e["sequence"] == v["action_sequence"]), {}
        )
        if (
            not p
            or p["receiver"] != actor
            or args["recipient"] != p["producer"]
            or args["task_id"] != p["task"]
            or e.get("actor_id") != actor
            or e["sequence"] <= p["delivery_sequence"]
            or e["kind"] not in ("edit", "patch_fixed", "test", "organization_v216:delivered")
        ):
            self.org_reject(
                "Adoption needs an addressed product plus your own subsequent action.",
                "unbound_product_use",
            )
        return {
            **v,
            "actor": actor,
            "meaning": "explicit receiver use claim with actual subsequent action; causal impact unknown",
        }

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if self.protocol().get("graph_control") and tool == "assign_verification":
            self.org_reject(
                "Request a verification assignment from organization_strategy with send_message.",
                "graph_authority",
            )
        if tool == "send_message" and arguments.get("recipient") == OSA:
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            if not arguments.get("organization_request") or set(arguments) - {
                "recipient",
                "task_id",
                "organization_request",
                "body",
            }:
                self.org_reject(
                    "Use the public blocker, needed_change and expected_product fields.",
                    "strategy_request_fields",
                )
            task = arguments["task_id"]
            if task not in self.dynamic()["work"]:
                self.org_reject("Select a current package.", "unknown_work_scope")
            req = arguments["organization_request"]
            if any(not req[k].strip() for k in ("blocker", "needed_change", "expected_product")):
                self.org_reject("Describe the work gap.", "empty_request")
            key = sha([actor, task, self.control()["version"], self.epoch(task), req])[:20]
            store = self.audit_state()["requests"]
            if key not in store:
                note = {"note": arguments["body"]} if arguments.get("body") else {}
                e = self._event_dynamic(
                    actor, "organization_request", task_id=task, request_id=key, **req, **note
                )
                store[key] = dict(
                    id=key,
                    task=task,
                    sender=actor,
                    version=self.control()["version"],
                    status="pending",
                    event_sequence=e["sequence"],
                    **req,
                    **note,
                )
            return {"strategy_request": deepcopy(store[key]), "organization_changed": False}
        if tool == "send_message" and (
            "organization_request" in arguments or not arguments.get("body")
        ):
            self.org_reject("Use body for an addressed peer message.", "peer_message_fields")
        product = arguments.get("work_product") if tool == "send_message" else None
        adoption = arguments.get("adoption") if tool == "send_message" else None
        if product or adoption:
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            if product and adoption:
                self.org_reject("Publish or acknowledge one product.", "product_identity")
            proof = (
                self._product_proof(actor, arguments)
                if product
                else self._adoption_proof(actor, arguments)
            )
            arguments = {
                k: v for k, v in arguments.items() if k not in ("work_product", "adoption")
            }
        result = super()._tool_project_action(actor, project_id, tool, arguments, interface_profile)
        if (product or adoption) and result.get("message_sequence"):
            seq = result["message_sequence"]
            if product:
                products = self.audit_state().setdefault("products", {})
                key = sha(
                    [proof["requirement"], proof["evidence_sequences"], proof["source_reference"]]
                )
                if key not in products:
                    products[key] = {**proof, "id": key, "delivery_sequence": seq, "adoptions": []}
                result["work_product_id"] = key
                row = self.audit_state()["patch_journal"][proof["order"]]
                row["fulfillment"] = {
                    "formed": True,
                    "product": key,
                    "duplicate_source": products[key]["order"] != proof["order"],
                    "validated": proof["validated"],
                    "adopted": bool(products[key]["adoptions"]),
                }
            elif adoption:
                products = self.audit_state()["products"]
                products[proof["product"]]["adoptions"].append({**proof, "sequence": seq})
                row = self.audit_state()["patch_journal"][products[proof["product"]]["order"]]
                row["fulfillment"]["adopted"] = True
        if tool in {"run_tests", "run_patch_review_tests"} and result.get("test_receipt"):
            seq = result["test_receipt"]["test_sequence"]
            event = next(e for e in reversed(self.state["software_events"]) if e["sequence"] == seq)
            row = self.test_receipt(event, arguments.get("patch_id"), result)
            result["versioned_test"] = deepcopy(row)
            result["matches_delivery_candidate"] = same_source(
                row, self.org_current_identity(FINAL)
            )
            result["next_verification_target"] = self.final_validation(actor)
        return result


def install(prepared, owner):
    world = previous.install(prepared, owner)
    world.__class__ = World
    owner.membership_profile = Profile(True)
    return world


def worker_view(raw, actor, role, version, history, world, runtime):
    from .software_context_builder_v230 import compact, identity, object_text
    from .software_organization_world_v211 import EDIT_TOOLS

    peers = world.available_workers() - set(runtime.stopped) - set(runtime.work_ended)
    shown, meta = previous.project(raw, actor, role, version, history, peers, True)
    if role != "worker":
        return shown, meta
    hidden = {"assign_verification"}
    if actor != FINAL:
        hidden.add("submit_integration")
    if not world._editable_packages(actor):
        hidden.update(EDIT_TOOLS)
        hidden.add("begin_work")
    if not any(
        not p["children"] and world._task(t)["owner"] == actor
        for t, p in world.dynamic()["work"].items()
    ):
        hidden.update({"complete_work", "complete_evidence", "reopen_work"})
    if not any(getattr(world, "can_retest", world._review_scopes)(actor, p) for p in world._software()["patches"].values()):
        hidden.update({"open_patch_review", "run_patch_review_tests", "org_review_patch"})
    catalog = [t for t in shown["tools"] if t["function"]["name"] not in hidden]
    send = next((t for t in catalog if t["function"]["name"] == "send_message"), None)
    if send is None:
        send = deepcopy(next(t for t in raw["tools"] if t["function"]["name"] == "send_message"))
        catalog.append(send)
    send["function"]["parameters"]["properties"]["recipient"]["enum"] = [
        *sorted(peers - {actor}),
        OSA,
    ]
    shown["tools"] = catalog
    if meta["snapshots"]:
        i = meta["snapshots"][-1]["index"]
        packet = object_text(shown["messages"][i]["content"])
        packet["work_authority"] = {
            "organization_changes": "Report the blocker and requested work via send_message to organization_strategy.",
            "validation": "A passing private workspace test is historical for a different final source. Publish or open the exact addressed candidate for independent review.",
            "target": world.final_validation(actor),
        }
        shown["messages"][i]["content"] = compact(packet)
        meta["items"][i]["shown_hash"] = identity(shown["messages"][i])
    meta["shown_wire"] = identity(shown)
    return shown, meta


class Execution(previous.Execution):
    def __init__(self, *args, **kw):
        from .software_fixed_organization_clone_v131 import clone_function
        from .software_organization_v232 import Endpoint

        super().__init__(*args, **kw)

        def context(raw, actor, role, version, history):
            w = self.runtime.prepared.world if self.runtime else None
            if w and w.protocol().get("graph_control"):
                return worker_view(raw, actor, role, version, history, w, self.runtime)
            return previous.display.ready_context(raw, actor, role, version, history)

        post = clone_function(
            Endpoint.post, {**Endpoint.post.__globals__, "checked_context": context}
        )
        self.worker.post = post.__get__(self.worker)
