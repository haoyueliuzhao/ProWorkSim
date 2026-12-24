"""Exercise the serialized OpenHands and OSA requests, without inference or grading."""

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from check_v358 import Control, check_surface, task, run, answer  # noqa: E402


class ControlR2(Control):
    delivery_guard = True

    def __init__(self, route=False):
        super().__init__("D")
        self.route = route
        self.seen = set()

    def __call__(self, m, wire):
        if m == "OSA":
            info = json.loads(wire["messages"][1]["content"])
            if any(t["kind"] == "review" for t in info["trigger"]):
                assert info["review"]["peer_checks"]["latest_distinct"]["kind"] == "same_status"
                assert any(
                    v["comparison"] == "same_status" for v in info["verification_receipts"].values()
                )
                self.seen.add("osa_equal_outcomes")
            if "latest_report" in info["review"]:
                assert info["review"]["latest_report"]["claim_verified_by_receipt"] == "unknown"
                self.seen.add("osa_claim")
        else:
            state = check_surface(wire)
            guide = wire["messages"][-1]["content"].split("\n", 3)[3]
            if m == "B" and not self.calls[m]:
                assert "candidate_review" not in state and "Challenge the current" not in guide
                self.seen.add("private_start")
            if m == "B" and "candidate" in state["assignment"]:
                local = json.loads(wire["messages"][-2]["content"].split("\n", 1)[1])
                fid = state["candidate_review"]["finding"]
                assert state["target_snapshot"] == local["review_targets"][fid]["tree"]
                assert "Challenge the current candidate independently" in guide
                if not self.route:
                    assert state["candidate_review"]["intent"] == "candidate"
                self.seen.add("challenge_exact_snapshot")
            if m == "A" and state.get("new_collaborator_material"):
                for row in state["new_collaborator_material"]:
                    assert row["claim_verified_by_receipt"] == "unknown"
                    if not row["peer_candidate_check_before_report"]:
                        self.seen.add("owner_claim")
        result = super().__call__(m, wire)
        if (
            not self.route
            and m == "OSA"
            and result["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "ROUTE"
        ):
            return answer(
                "REVISE",
                dict(
                    objective="Does the next candidate break a previously working case?",
                    expected_output="Version, observations and limitations",
                    requirement_refs=["R1"],
                    input_refs=["issue", "F1"],
                    deliver_to="A",
                    verification="candidate",
                ),
            )
        return result


if __name__ == "__main__":
    model = ControlR2(route="--route" in sys.argv[2:])
    term = run(task("django__django-11880", "D"), "D", model, Path(sys.argv[1]))
    assert model.bound and term["finished"]
    assert len(model.seen) == 5, model.seen
    print(
        json.dumps(dict(scripted=True, inference_calls=0, assertions=sorted(model.seen)), indent=2)
    )
