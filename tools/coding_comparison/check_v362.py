"""Scripted, isolated OpenHands SDK. Exercise setup failure -> OSA -> independent work -> delivery."""

from pathlib import Path
import json
import sys
import time
from check_v359 import Control, answer, check_surface, run, r, ART

MISSING = "unavailable_package_v362"
PROBE = "sympy/core/tests/test_v362_probe.py"
SOURCE = "sympy/core/symbol.py"


class Trial(Control):
    team_review = delivery_guard = incident_response = product_review = True

    def __init__(self):
        super().__init__("D")
        self.assigned = self.failed = self.alternative = self.owner_saw = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 25, (m, n)
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            if not self.assigned and "candidate" in state["bindable_inputs"].values():
                self.assigned = True
                return answer(
                    "REVISE",
                    dict(product="counterexample", requirement_refs=["R1"], input_refs=["issue"]),
                )
            if "test_setup" in [s["kind"] for s in state["trigger"]]:
                failure = state["recent_test_setup_failures"][-1]
                assert failure["module"] == MISSING and failure["test_target"] == PROBE
                assert set(failure["versions"]) == {"baseline", "checked"}
                assert state["observed_dependency_failures"][-1]["count"] == 1
                self.failed = True
                return answer(
                    "REVISE",
                    dict(
                        product="alternative",
                        requirement_refs=["R1"],
                        input_refs=["issue", self.fid],
                        focus="ASSUME_PREDETERMINED_CAUSE",
                    ),
                )
            return answer("KEEP", {})
        state = check_surface(wire)
        if m == "A":
            if n == 1:
                return answer("terminal", dict(command="echo '# fixture marker' >> " + SOURCE))
            if state.get("recent_test_setup_failures"):
                assert state["recent_test_setup_failures"][-1]["module"] == MISSING
                self.owner_saw = True
            if self.alternative and self.owner_saw and state["partner_on_standby"]:
                return answer("finish", dict(message="Scripted control"))
            time.sleep(0.3)
            return answer("terminal", dict(command=f"echo owner-{n}"))
        if n == 1:
            return answer(
                "file_editor", dict(command="view", path="/testbed/" + SOURCE, view_range=[1, 4])
            )
        if state["assignment"].get("product") == "alternative":
            assert list(state["assigned_inputs"]) == ["issue"]
            assert "candidate_review" not in state and "independent_comparison" in state
            assert "ASSUME_PREDETERMINED_CAUSE" not in str(wire)
            assert not state["capabilities"]["apply_artifact"]
            self.alternative = True
            return answer(
                "finish", dict(message="Independent source assessment only. No executable result.")
            )
        if "candidate_review" not in state:
            return answer("terminal", dict(command=f"echo investigate-{n}"))
        if not hasattr(self, "fid"):
            self.fid = state["candidate_review"]["finding"]
            return answer(
                "file_editor",
                dict(
                    command="create",
                    path="/testbed/" + PROBE,
                    file_text="import " + MISSING + "\n\ndef test_probe():\n    assert True\n",
                ),
            )
        return answer("public_test", dict(mode="compare", finding=self.fid, target=PROBE))


if __name__ == "__main__":
    model = Trial()
    folder = Path(sys.argv[1])
    public = r.base.public_task(r.CODE / r.read(ART / "b.json")["panel"], "sympy__sympy-21612")
    term = run(public, "D", model, folder)
    events = r.read(folder / "timeline.json")
    errors = [
        e for e in events if e["event_type"] == "execution_incident" and e.get("module") == MISSING
    ]
    assert model.failed and model.alternative and model.owner_saw and term["finished"]
    assert len(errors) == 1
    views = r.read(folder / "organization.json")["views"]
    observations = [
        node for node in views["evidence"]["nodes"].values() if node.get("setup_errors")
    ]
    assert len(observations) == 1 and observations[0]["type"] == "Observation"
    run_id = observations[0]["test_run_id"]
    for run in (run_id, run_id + ".base"):
        assert views["artifact"]["nodes"][run]["load_failure"]["module"] == MISSING
    assert PROBE not in r.read(folder / "prediction.json")["model_patch"]
    print(
        json.dumps(
            dict(
                scripted=True,
                model_calls=0,
                osa_received=model.failed,
                owner_received=model.owner_saw,
                graph_observation=run_id,
                issue_only_alternative=model.alternative,
                owner_finished=term["finished"],
                incident=errors[0]["public_test"],
            ),
            indent=2,
        )
    )
