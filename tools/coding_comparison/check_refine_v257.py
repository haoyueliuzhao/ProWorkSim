"""No-provider controls on real archived decision inputs."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_refine_v257 as run
from proworksim import software_osa_refinement_v257 as p


def tool(name, raw):
    return {
        "choices": [{"message": {"tool_calls": [{"function": {"name": name, "arguments": raw}}]}}]
    }


def main():
    past = run.read(run.q.ROOT / "artifacts" / run.SOURCE / "results.json")
    for task, arms in past.items():
        state = run.read(run.PARENT / task / "state.json")
        good = next(
            (
                z["answer"]
                for z in arms["B"]
                if z["valid"]
                and not p.rule_findings(state, {"compiled": True, "answer": z["answer"]})
            ),
            None,
        )
        if good:
            break
    original = deepcopy(state)
    w = p.current.wire(state)
    good = tool("activate_organization", json.dumps(good))
    bad = tool("activate_organization", "{")
    results = []
    for arm, first, verdict, last, expected, stages in [
        ("B", good, "ACCEPT", None, "selected", ["draft", "critique"]),
        ("B", good, "ABSTAIN", None, "withheld_by_reviewer", ["draft", "critique"]),
        ("B", bad, "REVISE", good, "selected", ["draft", "critique", "rewrite"]),
        ("B", good, "BAD", None, "review_invalid", ["draft", "critique"]),
        ("C", good, None, None, "selected", ["draft"]),
        ("C", bad, None, good, "selected", ["draft", "rewrite"]),
        ("C", bad, None, bad, "withheld_by_rules", ["draft", "rewrite"]),
    ]:
        seen = []

        def call(stage, wire):
            seen.append(stage)
            return {
                "draft": first,
                "critique": tool(
                    "review_proposal",
                    json.dumps(
                        {"decision": verdict, "finding": "Check the actual public invocation."}
                    ),
                ),
                "rewrite": last,
            }[stage]

        r = p.decide(state, arm, w, call)
        assert seen == stages and r["disposition"] == expected and state == original
        results.append(dict(arm=arm, stages=seen, disposition=expected))
    run.save(run.ART / "controls.json", dict(task=task, controls=results, api_calls=0))


if __name__ == "__main__":
    main()
