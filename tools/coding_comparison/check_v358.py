"""Exercise live SDK boundaries with scripted choices. No language model is called."""

from pathlib import Path
import sys
import json
from check_v357 import Fixture, answer, check_surface, task
from proworksim_coding.structured import run


class Control(Fixture):
    def __call__(self, m, wire):
        if m == "OSA":
            self.calls[m] += 1
            self.used += 100
            state = json.loads(wire["messages"][1]["content"])
            actions = state["available_actions"]
            assert actions == [t["function"]["name"] for t in wire["tools"]]
            ref = state["current_organization"]["bindings"]["B"]
            if self.calls[m] == 1:
                return answer(
                    "REVISE",
                    dict(
                        assignment_id=ref,
                        objective="Does the next candidate cover the user entry point?",
                        expected_output="Observed differences and limitations",
                        requirement_refs=["R1"],
                        input_refs=["issue"],
                        deliver_to="A",
                        verification="investigate",
                        reason="private-audit-note",
                    ),
                )
            if any(e["kind"] == "review" for e in state["trigger"]):
                return answer("END", dict(assignment_id=ref, reason="completed"))
            if "ROUTE" in actions:
                return answer("ROUTE", dict(input_refs=["F1"], recipient="B"))
            return answer("KEEP", {})
        state = check_surface(wire)
        if m == "A" and not self.calls[m]:
            self.calls[m] += 1
            self.used += 100
            return answer("terminal", dict(command="echo '# fixture' >> django/forms/fields.py"))
        if m == "B" and self.calls[m] == 1:
            assert "candidate" not in state["assignment"]
            assert not state["capabilities"]["apply_artifact"]
        return super().__call__(m, wire)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    model = Control("D")
    term = run(task("django__django-11880", "D"), "D", model, out)
    events = json.loads((out / "timeline.json").read_bytes())
    ops = [e["operation"] for e in events if e["event_type"] == "partner_decision"]
    checks = [e for e in events if e["event_type"] == "artifact_review"]
    assert term["finished"] and model.bound and ops == ["REVISE", "ROUTE", "END"], ops
    assert len(checks) == 1 and checks[0]["result"]["tests"] > 0
    assert any(
        e["event_type"] == "review_presented" and e["source_event"] == checks[0]["event_id"]
        for e in events
    )
    assert any(
        e["event_type"] == "assignment_presented"
        and e["available"].get("F1", {}).get("tree") == checks[0]["project_version"]
        for e in events
    )
    result = dict(
        operations=ops,
        model_calls=0,
        scripted=True,
        owner_received=True,
        test=checks[0]["result"],
        finished=term["finished"],
    )
    (Path(__file__).resolve().parents[2] / "artifacts/local-v358/sdk.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(result)
