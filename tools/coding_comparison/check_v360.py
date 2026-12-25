"""Scripted SDK control. No inference. Use the real detector, handoff and integration."""

import json
import sys
from pathlib import Path

from check_v359 import Control, answer, check_surface, r, run, ART


class Exercise(Control):
    team_review = delivery_guard = incident_response = True

    def __init__(self):
        super().__init__("D")
        self.ambiguous = self.transfer = self.resumed = self.sent = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 20, (m, n)
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            if any(x["kind"] == "sdk_stuck" for x in state["trigger"]):
                if not self.ambiguous:
                    self.ambiguous = True
                    result = answer("KEEP", {})
                    result["choices"][0]["message"]["tool_calls"] += answer("END", {})["choices"][
                        0
                    ]["message"]["tool_calls"]
                    return result
                assert state["correction"] and "REVISE" in state["available_actions"]
                self.transfer = True
                return answer(
                    "REVISE",
                    dict(
                        objective="Can you produce a minimal patch instead?",
                        expected_output="A candidate for integration",
                        requirement_refs=["R1"],
                        input_refs=["issue"],
                        deliver_to="A",
                        verification="investigate",
                        responsibility="implement",
                    ),
                )
            return answer("KEEP", {})
        state = check_surface(wire)
        if m == "B":
            if n == 1:
                return answer(
                    "file_editor",
                    dict(command="view", path="/testbed/sympy/core/symbol.py", view_range=[1, 4]),
                )
            if state.get("primary_implementer") == "B" and not self.sent:
                if not getattr(self, "changed", False):
                    self.changed = True
                    return answer(
                        "terminal", dict(command="echo '# v360 marker' >> sympy/core/symbol.py")
                    )
                self.sent = True
                return answer("share", dict(message="Scripted candidate marker", attach_patch=True))
            return answer("terminal", dict(command=f"echo control-{n}"))
        if n == 1:
            return answer("terminal", dict(command="python -c 'import missing_v360_fixture'"))
        if n == 2:
            result = answer("think", {})
            for _ in range(2):
                result["choices"][0]["message"]["tool_calls"] += answer("think", {})["choices"][0][
                    "message"
                ]["tool_calls"]
            return result
        assert self.transfer and state.get("primary_implementer") == "B", state.get(
            "primary_implementer"
        )
        self.resumed = True
        if state["owner_progress"]["changed"]:
            return answer("finish", dict(message="Scripted integration only."))
        files = state["capabilities"]["apply_artifact"]
        if files:
            return answer("apply_artifact", dict(finding=files[0]))
        return answer("terminal", dict(command=f"echo await-{n}"))


if __name__ == "__main__":
    p = r.read(ART / "b.json")
    public = r.base.public_task(r.CODE / p["panel"], "sympy__sympy-21612")
    folder = Path(sys.argv[1])
    model = Exercise()
    term = run(public, "D", model, folder)
    events = r.read(folder / "timeline.json")

    def count(tag):
        return sum(e["event_type"] == tag for e in events)

    assert term["finished"] and model.resumed and model.sent and count("owner_recovery") == 1
    assert "v360 marker" in r.read(folder / "prediction.json")["model_patch"]
    assert any(e.get("module") == "missing_v360_fixture" for e in events)
    assert count("implementation_handoff") == 1
    print(
        json.dumps(
            dict(
                scripted=True,
                model_calls=0,
                sdk_stall_recovered=True,
                conflicting_choice_corrected=model.ambiguous,
                partner_patch_integrated=True,
                dependency_extracted=True,
                finished=term["finished"],
            ),
            indent=2,
        )
    )
