"""Synthetic offline control of supported and rejected updates, without modifying studied libraries."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, save
from proworksim.software_adaptation_memory import ExperienceStore
from proworksim.software_adaptation_updates import amend


def run():
    data = ExperienceStore("response").export()
    seed = data["version"]
    events = []
    refusals = []

    def record(conditions=None, **extra):
        return dict(
            conditions=conditions or ["public_failure"],
            advice="assign an independent check on the accessible version",
            level="E2",
            **extra,
        )

    def evidence(task, category, **extra):
        return dict(
            task=task, kind=category, source="synthetic-receipt/" + task, version="v1", **extra
        )

    def apply(op, value, refs):
        nonlocal data
        data, e = amend(data, data["version"], op, "response-pattern", value, refs)
        events.append(e)

    def reject(name, old, op, value, refs):
        try:
            amend(data, old, op, "response-pattern", value, refs)
        except ValueError as exc:
            refusals.append(dict(case=name, reason=str(exc)))
        else:
            raise ValueError("Invalid update accepted: " + name)

    apply("ADD", record(), [evidence("source", "proposal")])
    apply(
        "EDIT",
        record(["public_failure", "accessible_patch"]),
        [evidence("amendment", "changed_contract")],
    )
    reject(
        "replayed editing base", seed, "UPVOTE", record(), [evidence("later", "validated_adoption")]
    )
    reject(
        "proposal-only support",
        data["version"],
        "UPVOTE",
        record(),
        [evidence("later", "proposal")],
    )
    apply("UPVOTE", record(), [evidence("later", "validated_adoption")])
    reject(
        "same observation counted again",
        data["version"],
        "UPVOTE",
        record(),
        [evidence("later", "validated_adoption")],
    )
    apply("DOWNVOTE", record(), [evidence("idle", "failed_validation")])
    reject(
        "unsupported comparative upgrade",
        data["version"],
        "EDIT",
        {**record(), "level": "E3", "comparison_endpoint": "delivery"},
        [evidence("other", "proposal")],
    )
    apply(
        "CONTRADICT",
        record(["public_failure", "already_verified"]),
        [evidence("duplicate", "counterexample")],
    )
    apply("DEPRECATE", record(), [evidence("retired", "retired_contract")])
    save(
        ART / "libraries/update-control.json",
        dict(
            passed=not data["rules"]["response-pattern"]["active"],
            operations=events,
            refusals=refusals,
            synthetic=True,
            studied_libraries_modified=False,
        ),
    )


if __name__ == "__main__":
    run()
