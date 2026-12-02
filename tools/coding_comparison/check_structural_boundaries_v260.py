"""Counterfactual boundary checks on copies of real SDK public packets."""

from copy import deepcopy
import json
from pathlib import Path
from proworksim import software_osa_structural_v260 as policy

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "runs/coding-baselines-25-20261130/generation/osa-structural-v260/sdk-states"
DEST = ROOT / "artifacts/osa-structural-v260-1/boundary-controls.json"


def check(name, stage, family, change):
    original = json.loads((SRC / (stage + ".json")).read_bytes())
    state = deepcopy(original)
    facts = state["project_graph"]["structural_facts"]

    def offered():
        return {c["family"] for c in policy.alternatives(state, facts).values()}

    assert family in offered(), (stage, family)
    change(state, facts)
    assert family not in offered(), name
    return dict(control=name, stage=stage, family=family, removed=True)


def main():
    transfer = "transfer_adopted_work"
    adopted = "adopted_before_transfer"
    dependent = "delegate_with_prerequisite"
    stage = "open_siblings"
    integrate = "integrate_addressed_patch"
    delivered = "upstream_ready"
    checks = [
        check(
            "different_tree",
            adopted,
            transfer,
            lambda s, f: f["handoffs"][0].update(exact_tree=False),
        ),
        check(
            "addressed_but_unadopted",
            adopted,
            transfer,
            lambda s, f: f["handoffs"][0].update(adopted=False),
        ),
        check(
            "outgoing_version_advanced",
            adopted,
            transfer,
            lambda s, f: f["owner_versions"]["work_root"].update(version_id="later"),
        ),
        check(
            "another_transfer_pending",
            adopted,
            transfer,
            lambda s, f: f["pending_transfers"].append("work_root"),
        ),
        check(
            "no_independent_reviewer_available",
            adopted,
            transfer,
            lambda s, f: f["available"].remove("member_003"),
        ),
        check(
            "budget_below_one_turn",
            adopted,
            transfer,
            lambda s, f: s["resources"].update(available_tokens=policy.controller.CALL_BOUND - 1),
        ),
        check(
            "downstream_already_authored",
            stage,
            dependent,
            lambda s, f: s["organization_graph"]["work"]["regression"]["authors"].append(
                "member_001"
            ),
        ),
        check(
            "dependency_would_cycle",
            stage,
            dependent,
            lambda s, f: s["organization_graph"]["work"]["behavior"]["dependencies"].append(
                "regression"
            ),
        ),
        check(
            "upstream_patch_already_adopted",
            delivered,
            integrate,
            lambda s, f: f["handoffs"][0].update(adopted=True),
        ),
        check(
            "recipient_no_longer_active",
            delivered,
            integrate,
            lambda s, f: f["available"].remove("member_002"),
        ),
        check("frozen_organization", stage, dependent, lambda s, f: s.update(condition="K")),
    ]
    DEST.write_text(
        json.dumps(
            dict(
                method="One counterfactual change to each copied SDK packet; no new model or worker outcome.",
                checks=checks,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
