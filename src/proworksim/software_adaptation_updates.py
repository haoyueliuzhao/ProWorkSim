"""Evidence-checked, offline amendments to a frozen organization experience library."""

from copy import deepcopy
from .software_adaptation_memory import ExperienceStore, key


def amend(frozen, expected_version, op, rule_id, proposed, evidence):
    """Return a new version and its receipts. The execution-time reader keeps its original mapping."""
    original = ExperienceStore(frozen["stage"])
    original.rules = deepcopy(frozen["rules"])
    original.log = deepcopy(frozen["events"])
    if original.export()["version"] != expected_version or frozen["version"] != expected_version:
        raise ValueError("Amendment targets a different library version")
    previous = frozen["rules"].get(rule_id, {})
    if op != "ADD" and not previous.get("active"):
        raise ValueError("An amendment requires an active source rule")
    if not evidence or any(
        not e.get("source") or not e.get("task") or not e.get("kind") for e in evidence
    ):
        raise ValueError("Bind new observations to their source task and trace")
    record = deepcopy(proposed)
    editable = {
        "conditions",
        "advice",
        "boundary",
        "level",
        "operations",
        "paired_evidence",
        "comparison_endpoint",
    }
    if set(record) - editable:
        raise ValueError("Amendments cannot replace history or lifecycle metadata")
    record["source"] = [e["source"] for e in evidence]
    if (
        not isinstance(record.get("conditions"), list)
        or not record["conditions"]
        or any(not isinstance(c, str) or not c.strip() for c in record["conditions"])
    ):
        raise ValueError("State observable application conditions")
    if not str(record.get("advice", "")).strip():
        raise ValueError("Describe the operation or revised boundary")
    if record.get("level") == "E3":
        matches = {}
        for e in evidence:
            if (
                e["kind"] == "matched_outcome"
                and e.get("checkpoint")
                and e.get("contrast")
                and type(e.get("resolved")) is bool
            ):
                subject = (e["task"], e["checkpoint"], e["contrast"])
                matches.setdefault(subject, {}).setdefault(e.get("arm"), set()).add(e["source"])
        if not any(
            "control" in arms
            and "treatment" in arms
            and arms["treatment"].isdisjoint(arms["control"])
            for arms in matches.values()
        ):
            raise ValueError(
                "E3 needs two distinct traces, a matched decision and observed endpoints"
            )
        if not record.get("comparison_endpoint"):
            raise ValueError("Specify the paired endpoint")
        record["paired_evidence"] = record["source"]
    if op in {"UPVOTE", "DOWNVOTE", "CONTRADICT"}:
        past = set(previous.get("source_tasks") or [])
        for x in previous.get("observations") or []:
            if isinstance(x, dict) and x.get("task"):
                past.add(x["task"])
        if not any(e["task"] not in past for e in evidence):
            raise ValueError("No independent task observation")
        valid = {
            "UPVOTE": {"validated_adoption", "matched_outcome"},
            "DOWNVOTE": {"counterexample", "failed_validation", "matched_outcome"},
            "CONTRADICT": {"counterexample"},
        }[op]
        if not any(e["kind"] in valid and e.get("version") for e in evidence):
            raise ValueError("A new proposal alone cannot support this update")
    if op == "CONTRADICT" and set(record["conditions"]) == set(previous["conditions"]):
        raise ValueError("A contradiction needs the distinguishing context")
    if op == "DEPRECATE" and not any(
        e["kind"] in {"retired_contract", "superseded", "failed_validation"} for e in evidence
    ):
        raise ValueError("Specify the evidence for retiring this rule")
    original.apply(op, rule_id, record)
    original.rules[rule_id]["observations"].extend(deepcopy(evidence))
    result = original.export()
    return result, dict(
        operation=op,
        prior=expected_version,
        current=result["version"],
        rule=rule_id,
        evidence=key(evidence),
    )
