"""Direct repository observations for coding members. No simulation approval pipeline."""

from copy import deepcopy
from . import software_assignment_contract as contract
from . import software_benchmark_world_v054 as repository
from .software_benchmark_public_tests_v110 import capabilities
from .software_fixed_organization_world_v065 import SoftwareCollaborationPort
from .software_organization_context_v313 import current
from .software_coding_surface import VERSION
from .software_candidate_finish import SIGNER


class CodingPort(SoftwareCollaborationPort):
    def observe(self):
        w = self._session._world
        # One locked repository snapshot, including only addressed peer events.
        result = repository.SoftwareCollaborationPort.observe(self)
        result.update(
            profile=VERSION,
            interface_revision=VERSION,
            public_test_selection=capabilities(w.public_test_entry),
            aligned_resource_allowances=deepcopy(w._software()["case"]["team_limits"]),
        )
        result.pop("execution_condition", None)
        result.pop("scheduling", None)
        return result


def status(w, actor):
    artifact, version = w._object(actor, contract.PROJECT, alias=actor)
    jobs = w.dynamic()["work"]
    channels = []
    for record in w.control().get("channel_requests", {}).values():
        if actor in (record["sender"], record["recipient"]):
            row = deepcopy(record)
            if row["sender"] != actor:
                row.pop("routing_excerpt", None)
            channels.append(row)
    return dict(
        organization_context=current(w, actor),
        accessible_sources=dict(
            own=dict(object_id=artifact["artifact_id"], version_id=version),
            published_patches=contract.patch_refs(w, actor),
        ),
        writable_packages={
            tid: jobs[tid].get("file_scope") or "package scope"
            for tid in w._editable_packages(actor)
        },
        active_work=deepcopy(w.dynamic()["active_work"]),
        channel_requests=channels,
        peer_findings=contract.findings.view(w, actor),
        assigned_products=[
            dict(
                assignment_id=k,
                work_package_ids=contract.package_ids(j, w),
                receiver=j["decision"]["product"]["receiver"],
                expected=j["decision"]["product"]["expected"],
                since_sequence=j["after_sequence"],
            )
            for k, j in w.audit_state()["patch_journal"].items()
            if j.get("status") == "CHANGE"
            and j.get("expected", {}).get("producer") == actor
            and j.get("decision", {}).get("product")
        ],
    )


def readiness(w, actor):
    terminal = w.protocol()["terminal"]
    gaps = []
    actions = []
    state = terminal or "CANDIDATE_AVAILABLE"
    if not terminal:
        summary = w.candidate_summary(SIGNER)
        paths = summary["recorded_conflicts"]
        if paths:
            state = "BLOCKED"
            gaps = [dict(kind="unresolved_integration_conflict", paths=paths)]
            actions = [dict(actor=SIGNER, tool="read_file", path=paths[0])]
        elif not summary["changed_paths"]:
            state = "EMPTY_CANDIDATE"
            gaps = [dict(kind="no_change")]
            actions = [dict(actor=SIGNER, tool="diff_workspace")]
    return dict(
        state=state,
        terminal=bool(terminal),
        contract=w.completion_contract,
        ready_to_submit=actor == SIGNER and state == "CANDIDATE_AVAILABLE",
        explicit_submission_available=actor == SIGNER and not terminal and state != "BLOCKED",
        gaps=gaps,
        next_actions=actions,
        final_validation=w.final_validation(SIGNER),
    )
