"""Describe the event, task and repository support behind the unchanged experience retrieval."""

from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
import run_experience_panel_v275 as panel


def repository(task):
    match = re.fullmatch(r"(.+__.+)-[0-9]+", task)
    if not match:
        raise ValueError("Missing SWE-bench repository: " + task)
    return match.group(1).replace("__", "/", 1)


def main():
    library = panel.load_library()
    rules = {}
    for key, rule in library.rules.items():
        if not rule["active"] or rule["observation_strength"] != "E1":
            continue
        support = []
        for ref in sorted(set(rule["support"]) | set(rule["sources"])):
            case = library.sources[ref]
            if case["split"] != "train":
                raise ValueError("Source outside the training partition")
            # An old endorsement might predate a revision to the rule's conditions.
            if (
                rule["family"] in case["families"]
                and set(rule["when"]) <= set(case["signals"])
                and rule["observation"] in case["facts"]
            ):
                support.append(case)
        tasks = sorted({c["task"] for c in support})
        rules[key] = dict(
            advice=rule["advice"],
            observation=rule["observation"],
            current_matching_receipts=len(support),
            tasks=tasks,
            repositories=sorted({repository(t) for t in tasks}),
            documented_counter_or_caution_refs=sorted(set(rule["counter"]) | set(rule["cautions"])),
        )

    def exposure(task, ids):
        rows = []
        for rule in ids:
            entry = rules[rule]
            if task in entry["tasks"]:
                raise ValueError("Task leaked between source and evaluation")
            repos = set(entry["repositories"])
            rows.append(
                dict(
                    rule_id=rule,
                    matching_receipts=entry["current_matching_receipts"],
                    distinct_source_tasks=len(entry["tasks"]),
                    different_source_repositories=sorted(repos - {repository(task)}),
                )
            )
        return dict(task=task, shown=rows)

    disjoint = ROOT / "artifacts/osa-experience-v274-3"
    native = [exposure(c["task"], c["shown"]) for c in read(disjoint / "protocol.json")["cases"]]
    opening = []
    for c in read(panel.ART / "intake.json")["rows"]:
        task = c["instance_id"]
        packet = read(panel.ART / "inputs" / (task + ".json"))
        retrieved = library.retrieve(packet, opening=True, validate_resources=True)
        opening.append(exposure(task, [r["rule_id"] for r in retrieved]))

    def count(rows):
        exposures = [r for t in rows for r in t["shown"]]
        return dict(
            cases=len(rows),
            cases_with_cards=sum(bool(t["shown"]) for t in rows),
            card_occurrences=len(exposures),
            distinct_cards=len({r["rule_id"] for r in exposures}),
            occurrences_with_external_repository=sum(
                bool(r["different_source_repositories"]) for r in exposures
            ),
            external_repository_in_any_shown_card=sum(
                any(r["different_source_repositories"] for r in t["shown"]) for t in rows
            ),
        )

    save(
        disjoint / "source-coverage.json",
        dict(
            library=library.digest,
            rules=rules,
            native_decisions=dict(summary=count(native), cases=native),
            planned_opening_retrieval=dict(summary=count(opening), cases=opening),
            scope="Descriptive provenance of the frozen library. Support requires an observed event consistent with the rule's current conditions. Distinct repositories do not establish independent replications or beneficial impact. The opening calculation uses only frozen public input and calls no model.",
            api_calls=0,
        ),
    )


if __name__ == "__main__":
    main()
