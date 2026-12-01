"""Replay the actual compound decision and exercise the new public view in a real SDK fixture."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]
from proworksim import software_osa_evidence_v254_1 as revised
from proworksim.software_report_use_v254_1 import report_objects
from check_membership_v247 import exercise
from run_dynamic_panel_v248 import Signals


def sdk(w, rt, root):
    ob = revised.Observer(None, "coverage", 5)
    ob.attach(
        w,
        rt,
        dict(requirements=[dict(id="behavior", exact_public_quote="update sample.py")]),
        root,
        Signals(),
        dict(problem_statement="update sample.py"),
    )
    state = revised.public_state(w, rt, {"coverage": ob.envelope("control")}, "O-DYNAMIC")
    menu = list(state["candidates"])
    actual = revised.wire(state)
    assert (
        json.loads(actual["messages"][-1]["content"])["project_graph"]["work_review"][
            "matched_reports"
        ]
        == []
    )
    assert "expected outcome" in actual["messages"][0]["content"]
    return dict(available=len(menu), evidence_on_wire=True, paid_model_calls=0)


def main():
    folder = (
        ROOT
        / "runs/coding-baselines-25-20261130/generation/osa-evidence-v254/v3/sympy__sympy-11618/episode/decisions/0076"
    )
    state = json.loads((folder / "state.json").read_bytes())
    decision = json.loads((folder / "decision.json").read_bytes())
    (candidate,) = [
        c for c in state["candidates"].values() if c["operations"] == decision["completed"]
    ]
    before = candidate["role_product"].copy()
    revised.correct_roles(state)
    after = candidate["role_product"]
    assert before["producer"] == before["recipient"] and (
        after["producer"],
        after["recipient"],
    ) == ("member_003", "member_001")
    assert list(report_objects('{"k":1,"k":2}')) == []
    assert list(report_objects('bad example {"a":1}')) == []
    with TemporaryDirectory() as tmp:
        report = exercise(Path(tmp), graph_control=sdk)
    report.update(
        old_contract=before,
        new_contract=after,
        operations_changed=candidate["operations"] != decision["completed"],
    )
    (ROOT / "artifacts/osa-evidence-v254/review-binding-control.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(report)


if __name__ == "__main__":
    main()
