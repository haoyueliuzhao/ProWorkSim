"""End-to-end scripted checks with real SDK, isolated checkouts, and public tests."""

from collections import Counter
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import time

from check_v358 import Control, answer, check_surface, run
from native_v358r2 import runner as r, ART


class Exercise(Control):
    team_review = True
    delivery_guard = True

    def __init__(self, runner):
        super().__init__("D")
        self.runner = runner
        self.checked = False
        self.recalled = False
        self.baseline = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 50, (m, n)
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            idle = state["current_organization"]["partner_on_standby"]
            menu = {v["function"]["name"]: v["function"] for v in wire["tools"]}
            assert "max_tokens" not in menu["REVISE"]["parameters"]["properties"]
            if idle and "candidate" in state["bindable_inputs"].values() and not self.recalled:
                self.recalled = True
                return answer(
                    "REVISE",
                    dict(
                        objective="Could this candidate break an existing behavior?",
                        expected_output="An independent counterexample with limitations",
                        requirement_refs=["R1"],
                        input_refs=["issue"],
                        verification="investigate",
                        deliver_to="A",
                    ),
                )
            return answer("KEEP", {})
        state = check_surface(wire)
        django = self.runner == "django"
        file = "django/forms/fields.py" if django else "sympy/core/symbol.py"
        path = (
            "tests/model_fields/test_v359_local.py"
            if django
            else "sympy/core/tests/test_v359_local.py"
        )
        if m == "A":
            if n == 1:
                return answer(
                    "public_test",
                    dict(
                        mode="run",
                        target="model_fields" if django else "sympy/core/tests/test_symbol.py",
                    ),
                )
            if n == 2:
                assert state["delivery"]["state"] == "BASELINE_CHECKED", state["delivery"]
                assert not state["owner_progress"]["changed"]
                self.baseline = True
            if not state["owner_progress"]["changed"] and state["partner_on_standby"]:
                return answer("terminal", dict(command="echo '# v359 fixture' >> " + file))
            if self.checked and state["partner_on_standby"]:
                return answer("finish", dict(message="Scripted fixture only."))
            time.sleep(0.45)
            return answer("terminal", dict(command=f"echo owner-{n}"))
        if n == 1:
            return answer(
                "file_editor", dict(command="view", path="/testbed/" + file, view_range=[1, 4])
            )
        if n == 2:
            return answer("finish", dict(message="Baseline investigation complete."))
        if n == 3:
            self.selected = state["candidate_review"]["finding"]
            assert self.selected in state["assigned_inputs"]
            body = (
                "from pathlib import Path\nimport unittest\nclass TestProbe(unittest.TestCase):\n    def test_marker(self):\n        assert 'v359 fixture' in (Path(__file__).resolve().parents[2] / '"
                + file
                + "').read_text()\n"
            )
            if not django:
                body = (
                    "from pathlib import Path\ndef test_marker():\n    assert 'v359 fixture' in (Path(__file__).resolve().parents[3] / '"
                    + file
                    + "').read_text()\n"
                )
            return answer(
                "file_editor", dict(command="create", path="/testbed/" + path, file_text=body)
            )
        if n == 4:
            return answer("public_test", dict(mode="compare", finding=self.selected, target=path))
        self.checked = True
        return answer("finish", dict(message="Comparison complete."))


def check(case):
    iid, runner = case
    p = r.read(ART / "b.json")
    public = r.base.public_task(r.CODE / p["panel"], iid)
    model = Exercise(runner)
    folder = Path(sys.argv[1]) / runner
    terminal = run(public, "D", model, folder)
    events = r.read(folder / "timeline.json")
    c = Counter(e["event_type"] for e in events)
    assert terminal["finished"] and model.recalled and model.checked and model.baseline
    assert c["partner_recalled"] == 1 and c["artifact_review"] == 1, c
    result = next(x["result"] for x in events if x["event_type"] == "artifact_review")
    assert result["status"] == "passed" and result["reference"]["status"] == "failed", result
    assert result["probe_blob"] == result["reference"]["probe_blob"]
    assert result["invocation"] == result["reference"]["invocation"]
    assert "test_v359_local.py" not in r.read(folder / "prediction.json")["model_patch"]
    return dict(
        runner=runner,
        baseline_labeled=True,
        standby=c["partner_standby"],
        recall=1,
        exact_candidate=True,
        shared_budget=True,
        probe_blob=result["probe_blob"],
        baseline="failed",
        candidate="passed",
        owner_finished=True,
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        proofs = list(
            pool.map(check, [("sympy__sympy-20590", "sympy"), ("django__django-13109", "django")])
        )
    print(json.dumps(dict(controls=proofs, scripted=True, inference_calls=0), indent=2))
