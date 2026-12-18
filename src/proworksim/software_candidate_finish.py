"""One explicit, version-bound completion on the designated integration tree."""

from copy import deepcopy

from . import software_assignment_contract as contract
from . import software_benchmark_candidates_v054 as candidates
from .storage import digest, json_bytes
from .software_context_builder_v230 import identity

VERSION = "candidate-finish-v300"
SIGNER = contract.core.FINAL
PROJECT = contract.PROJECT
TOOL = "submit_integration"
DESCRIPTION = (
    "Finish the team task now with the designated integrator's current tree. "
    "No arguments. Saves this exact version and ends all work. "
    "Public test failures, unpublished changes and open packages are recorded as they stand."
)
SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False, "required": []}
GUIDE = (
    "Current team contract: validate a public requirement through its user entrypoint, "
    "input and expected observable result. Derive expectations from the issue, public docs "
    "or existing behavior; mark assumptions. Regression checks can pass on both versions. "
    "Use tests and partner review where informative. Open packages, tests, pinning and "
    "reviews do not block finishing. Only member_001 can end work using submit_integration({}). "
    "Integrate desired peer changes before finishing; the exact current signer tree is graded. "
    "First derive what the user should observe from the public requirement, independently of your implementation. "
    "Then choose entrypoint, inputs and a target, boundary or regression check. If an expectation is inferred, "
    "state its basis. A baseline pass is legitimate for a regression. When the evidence supports the requested "
    "behavior, prefer finishing now over an optional review, another search or repetition of the same check. "
    "Continue if you can name an unresolved target failure, actual conflict or essential missing contribution. "
    "When tests disagree with the requirement, inspect that discrepancy and weigh it against the remaining budget."
)


def public_check(receipt):
    """Expose public observations and attributed claims separately; never infer expected behavior from exit status."""
    observed = receipt.get("observed") or {}
    control = (receipt.get("baseline_comparison") or {}).get("test_file_control") or {}
    return dict(
        worker_id=receipt.get("worker_id"),
        test_sequence=receipt.get("test_sequence"),
        source_reference=receipt.get("source_reference"),
        execution_status=receipt.get("execution_status"),
        selection=receipt.get("selection"),
        returncode=observed.get("returncode"),
        counts=observed.get("counts"),
        failed_examples=(receipt.get("named_failures") or [])[:3],
        claimed_requirements=(receipt.get("requirement_claims") or [])[:3],
        semantic_status=receipt.get("semantic_status", "unknown"),
        baseline_contrast=control.get("counts"),
    )


def declarations(rows):
    for row in rows:
        fn = row.get("function", row)
        if fn["name"] == TOOL:
            fn.update(description=DESCRIPTION, parameters=deepcopy(SCHEMA))
    return rows


class World(contract.World):
    completion_contract = VERSION

    def _tool_definitions(self, project_id):
        rows = super()._tool_definitions(project_id)
        return declarations(rows) if project_id == PROJECT else rows

    def candidate_summary(self, actor):
        _, _, bundle = self._bundle(actor)
        _, _, base = self._bundle(actor, baseline=True)
        changed = candidates.changed_paths(base, bundle)
        included = set(bundle["included_patch_ids"])
        patches = self._software()["patches"].values()
        reference = self.org_current_identity(actor)["source_reference"]
        tests = list(self.audit_state()["tests"].values())
        return dict(
            source_reference=reference,
            changed_paths=sorted(set().union(*changed.values())),
            recorded_conflicts=self._conflicts(actor),
            published_peer_patches_outside_tree=[
                p["patch_id"]
                for p in patches
                if p["author"] != actor and p["patch_id"] not in included
            ],
            open_packages=[k for k, v in self.dynamic()["work"].items() if not v["completion"]],
            public_checks=[public_check(t) for t in tests],
        )

    def _action_delivery_readiness(self, actor, project_id):
        out = super()._action_delivery_readiness(actor, project_id)
        # Keep diagnostic data for public-state readers. Only the designated signer finishes.
        out.update(
            state=self.protocol()["terminal"] or "CANDIDATE_AVAILABLE",
            ready_to_submit=not self.protocol()["terminal"],
            explicit_submission_available=not self.protocol()["terminal"],
            gaps=[],
            next_actions=[],
            on_explicit_submission=["save_designated_tree_and_finish"],
            contract=self.completion_contract,
        )
        return out

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if project_id != PROJECT or tool != TOOL:
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        if actor != SIGNER or actor not in self.available_workers():
            self.org_reject("Only the designated integrator may finish.", "not_final_integrator")
        self._validate_arguments(tool, arguments)
        state = self.protocol()
        if state.get("finish_receipt") and state["terminal"] == "DELIVERED":
            return deepcopy(state["finish_receipt"])
        self._guard(actor, project_id)
        return commit_candidate(self, actor)


def commit_candidate(self, actor):
    """Persist one explicitly authorized candidate after caller validation."""
    state = self.protocol()
    if actor != SIGNER or state["terminal"]:
        self.org_reject("Only the active signer may commit.", "not_final_integrator")
    summary = self.candidate_summary(actor)
    _, _, bundle = self._bundle(actor)
    self.source_provider.validate_files(
        self._software()["case"]["case_id"],
        bundle["files"],
        entry_metadata=bundle["entry_metadata"],
    )
    value = dict(
        delivery_id="delivery-1",
        actor_id=actor,
        contract=self.completion_contract,
        **self.org_current_identity(actor),
        source_sha256=digest(json_bytes(bundle)),
        included_patch_ids=list(bundle["included_patch_ids"]),
        test_sequence=None,
        candidate_summary=summary,
        message="Finish current integration tree",
    )
    if self._software()["deliveries"]:
        raise ValueError("Conflicting prior delivery")
    self._software()["deliveries"].append(value)
    event = self._event(actor, "submit", **{k: v for k, v in value.items() if k != "actor_id"})
    receipt = dict(
        delivery_id=value["delivery_id"],
        source_reference=value["source_reference"],
        submitted=True,
        episode_state="DELIVERED",
        no_further_model_opportunities=True,
    )
    state.update(
        terminal="DELIVERED",
        terminal_event=event["sequence"],
        terminal_identity=self.org_current_identity(actor),
        finish_receipt=receipt,
    )
    return deepcopy(receipt)


class Runtime(contract.Runtime):
    def delivery_window(self, budget):
        # Keep the existing final signer opportunity near the budget boundary.
        # Earlier opportunities continue under the ordinary organization schedule.
        if (
            budget["available_tokens"] < 2 * contract.CALL_BOUND
            and SIGNER in self.prepared.world.available_workers()
            and SIGNER not in self.stopped
            and SIGNER not in self.work_ended
        ):
            return SIGNER, contract.CALL_BOUND
        return None


class Profile(contract.Profile):
    runtime_type = Runtime

    def wire_tools(self):
        return declarations(super().wire_tools())


def install(prepared, owner):
    w = contract.install(prepared, owner)
    w.__class__ = World
    owner.membership_profile = Profile(True)
    return w


def worker_view(raw, actor, role, version, history, world, runtime):
    shown, meta = contract.worker_view(raw, actor, role, version, history, world, runtime)
    if role != "worker":
        return shown, meta
    shown["messages"][0]["content"] += "\n" + GUIDE
    if actor == SIGNER:
        if not any(t["function"]["name"] == TOOL for t in shown["tools"]):
            shown["tools"].append({"type": "function", "function": {"name": TOOL}})
        declarations(shown["tools"])
        summary = world.candidate_summary(actor)
        tests = summary.pop("public_checks")
        summary["public_checks_on_current_version"] = [
            t for t in tests if t["source_reference"] == summary["source_reference"]
        ][-4:]
        summary["other_version_check_count"] = sum(
            t["source_reference"] != summary["source_reference"] for t in tests
        )
        shown["messages"].append(
            dict(role="user", content="Current integration candidate: " + contract.compact(summary))
        )
    else:
        # Peer work is private until published. Only advise the author about their own tree.
        summary = world.candidate_summary(actor)
        ref = summary["source_reference"]
        fixed = [
            p["patch_id"]
            for p in world._software()["patches"].values()
            if p["author"] == actor and p["source_reference"] == ref
        ]
        if summary["changed_paths"]:
            shown["messages"].append(
                dict(
                    role="user",
                    content="Own contribution: "
                    + contract.compact(
                        dict(
                            version=ref,
                            changed_files=summary["changed_paths"][:12],
                            published_current_version=fixed,
                            next_step="If the signer needs these changes, publish this version with fix_patch and handoff_patch to the integrator. A private edit alone will not enter the candidate.",
                        )
                    ),
                )
            )
    meta.update(work_contract_revision=VERSION, shown_wire=identity(shown))
    return shown, meta


class Execution(contract.Execution):
    __init__ = contract.clone_function(
        contract.Execution.__init__,
        {**contract.Execution.__init__.__globals__, "worker_view": worker_view},
    )
