"""Reproduce the permission precondition of a compiled verification plan on a real SDK fixture."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_membership_v247 import exercise
from run_dynamic_panel_v248 import Signals
from proworksim import software_osa_bound_choice_v255_2 as policy


def main():
    root = HERE.parents[1]
    ver = "osa-verification-v256-2"
    raw = (
        root
        / "runs/coding-baselines-25-20261130/generation"
        / ver
        / "pallets__flask-5014/r3/B/result.json"
    )
    record = json.loads(raw.read_bytes())
    assert record["valid"] and record["answer"]["work_plan"]["first_tool"] == "begin_work"

    def worker(member, wire):
        assert member == "member_002" and "Verification work order" in json.dumps(wire["messages"])
        return "begin_work", {"task_id": "work_root"}

    def run(w, rt, folder):
        observer = policy.Observer(None, "coverage", 5)
        observer.attach(
            w,
            rt,
            {"requirements": [{"id": "behavior", "exact_public_quote": "Check sample.py"}]},
            folder,
            Signals(),
            {"problem_statement": "Check sample.py"},
        )
        state = policy.public_state(
            w, rt, {"coverage": observer.envelope("first_action_permission_control")}, "O-DYNAMIC"
        )
        key = next(
            k
            for k, c in state["candidates"].items()
            if any(op.get("role") == "independent_test_designer" for op in c["operations"])
        )
        target = next(iter(policy.original.targets(state)))
        choice = next(
            k for k, (cid, t, _) in policy.options(state).items() if (cid, t) == (key, target)
        )
        args = deepcopy(record["answer"])
        args["choice"] = choice
        args["assessment"]["evidence_refs"] = ["coverage"]
        rec = policy.apply(w, rt, state, args)
        assert rec["status"] == "CHANGE"
        rt.select_next()
        out = rt.step()
        assert out["worker_id"] == "member_002" and out["decision"]["action"] == "begin_work"
        resp = out["response"]
        assert not resp["ok"] and "not_owner" in json.dumps(resp)
        return dict(
            compiled=True,
            selected=out["worker_id"],
            tool=out["decision"]["action"],
            receipt=resp["command_id"],
            error=resp["error"],
            paid_calls=0,
        )

    with TemporaryDirectory() as tmp:
        data = exercise(Path(tmp), graph_control=run, scripted_action=worker)
    (root / "artifacts" / ver / "first-action-control.json").write_text(
        json.dumps(data, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
