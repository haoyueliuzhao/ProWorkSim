"""Unpaid controls on the frozen development panel; never recode an incompatible original choice."""

from copy import deepcopy
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from proworksim import software_osa_bound_choice_v255_2 as policy
from proworksim.software_organization_intent_v248_6 import compile_intent


def main():
    root = HERE.parents[1]
    version = "osa-verification-v256-1"
    archive = root / "artifacts" / version
    data = json.loads((archive / "results.json").read_bytes())
    example = next(x["answer"] for arms in data.values() for x in arms["B"] if x["valid"])
    controls = []
    for task in data:
        state = json.loads(
            (
                root
                / "runs/coding-baselines-25-20261130/generation"
                / version
                / task
                / "state.json"
            ).read_bytes()
        )
        menu = policy.options(state)
        assert set(c for c, _, _ in menu.values()) == set(state["candidates"]) | {"KEEP", "ABSTAIN"}
        for key, (choice, target, recipient) in menu.items():
            arg = deepcopy(example)
            arg["choice"] = key
            arg["assessment"]["anomaly_type"] = "UNKNOWN"
            arg["assessment"]["evidence_refs"] = [next(iter(state["project_graph"]))]
            for k in ("target", "recipient"):
                del arg["work_plan"][k]
            output = compile_intent(state, policy.intent(state, arg))
            assert output["decision"]["action"] == (
                choice if choice in ("KEEP", "ABSTAIN") else "CHANGE"
            )
            assert output["organization_patch"]["operations"] == state["candidates"].get(
                choice, {}
            ).get("operations", [])
            assert policy.unpack(state, arg)["work_plan"]["recipient"] == recipient
        controls.append(
            dict(task=task, legal_selections=len(menu), source_candidates=len(state["candidates"]))
        )
    (archive / "bound-choice-control.json").write_text(json.dumps(controls, indent=2) + "\n")
    print(sum(x["legal_selections"] for x in controls))


if __name__ == "__main__":
    main()
