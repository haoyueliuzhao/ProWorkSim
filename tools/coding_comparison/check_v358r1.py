"""Isolated SDK controls with scripted outputs. Never read official grading data."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys
from check_v358 import Control, answer, task, run, check_surface


class Closing(Control):
    delivery_guard = True

    def __init__(self, refuse):
        super().__init__("S")
        self.refuse = refuse
        self.used = 5000000 - 262300

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        assert self.calls[m] <= 2
        check_surface(wire)
        if self.calls[m] == 1:
            return answer("terminal", dict(command="echo '# fixture' >> django/forms/fields.py"))
        assert [x["function"]["name"] for x in wire["tools"]] == ["finish"]
        if self.refuse:
            return answer("terminal", dict(command="false"))
        return answer("finish", dict(message="Fixture only, no tests."))


class Blocked(Control):
    delivery_guard = True

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n <= 8
        check_surface(wire)
        if n == 1:
            return answer("terminal", dict(command="sleep 60", timeout=1))
        if n <= 5:
            return answer("terminal", dict(command="echo recovered"))
        return answer("finish", dict(message="End of recovery test."))


def check(pair):
    name, model = pair
    arm = model.arm
    model.delivery_guard = True
    out = Path(sys.argv[1]) / name
    term = run(task("django__django-11880", arm), arm, model, out)
    events = json.loads((out / "timeline.json").read_text())
    choices = [e["status"] for e in events if e["event_type"] == "delivery_choice"]
    handling = [i for e in events for i in e.get("interventions", [])]
    ops = [e.get("operation") for e in events if e["event_type"] == "partner_decision"]
    if name == "busy":
        assert "terminal_poll" in handling and "terminal_interrupt" in handling, handling
        assert any(
            e["event_type"] == "action"
            and e["exit_codes"] == [0]
            and "terminal" in e["tools"]
            and not e["interventions"]
            for e in events
        )
    elif name == "pair":
        assert model.bound and ops == ["REVISE", "ROUTE", "END"], ops
        assert any(e["event_type"] == "review_presented" for e in events)
    else:
        assert choices == (["not_submitted"] if model.refuse else ["finish"]), choices
    assert term["finished"] == (name != "decline"), term
    return dict(
        control=name, finished=term["finished"], choices=choices, handling=handling, operations=ops
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(
                check,
                [
                    ("finish", Closing(False)),
                    ("decline", Closing(True)),
                    ("busy", Blocked("S")),
                    ("pair", Control("D")),
                ],
            )
        )
    print(json.dumps(dict(scripted=True, inference_calls=0, controls=rows), indent=2))
