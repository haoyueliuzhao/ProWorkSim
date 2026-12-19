"""Version-specific checks in both branches. An observation is not a submission gate."""

from types import SimpleNamespace
from . import software_team_v334 as base
from .software_fixed_organization_clone_v131 import clone_function
from .software_context_builder_v230 import compact

Strategy = base.Strategy


def count_evidence(row):
    """Django subtest failures may outnumber distinct test methods."""
    diagnostic = row.get("diagnostic") or {}
    counts = diagnostic.get("counts") or {}
    run, failed = counts.get("tests_run"), counts.get("failed")
    unnamed = bool(
        row.get("execution_status") == "FAILED"
        and diagnostic.get("state") == "ASSERTION_FAILED"
        and row.get("executed_case_count") == 0
        and type(failed) is int
        and failed > 0
        and type(run) is int
        and run > 0
    )
    return dict(
        named_cases=row.get("executed_case_count"),
        runner_tests_run=run,
        runner_failures=failed,
        assertion_without_named_cases=unnamed,
    )


class World(base.World):
    def test_receipt(self, event, patch_id=None, report=None):
        row = super().test_receipt(event, patch_id, report)
        row["count_evidence"] = counts = count_evidence(row)
        if counts["assertion_without_named_cases"]:
            row["case_evidence"] = "assertion_observed_distinct_case_count_unknown"
        self.audit_state()["tests"][str(row["test_sequence"])].update(
            count_evidence=counts, case_evidence=row.get("case_evidence")
        )
        return row


def wire(shown, body, snapshots, s, limit):
    w = s["source_world"]
    actor = s["actor"]
    base.wire(shown, body, snapshots, s, limit)
    shown["messages"][0]["content"] += (
        "\nSeparate local self-checks from independent counterexamples (entry point, boundary, compatibility or regression) and checks of the integrated candidate. A changed assertion alone cannot establish correctness. State which version you actually checked. These are options, not extra submission requirements."
    )
    current = w.org_current_identity(actor)["source_reference"]
    warnings = [
        dict(receipt=t["test_sequence"], version=current["version_id"], **count_evidence(t))
        for t in w.audit_state()["tests"].values()
        if t["worker_id"] == actor
        and t["source_reference"] == current
        and count_evidence(t)["assertion_without_named_cases"]
    ]
    if warnings:
        body["decision_context"]["unnamed_assertions"] = dict(
            earlier_reports=warnings[-3:],
            meaning="An assertion ran and failed. Runner totals can include multiple subtests. Check applicability and later evidence; no distinct case count or coverage implied.",
        )
        shown["messages"][-1]["content"] = compact(body)


workflow = clone_function(
    base.workflow,
    {
        **base.workflow.__globals__,
        "World": World,
        "coding": SimpleNamespace(**{**vars(base.coding), "project": wire}),
    },
)
