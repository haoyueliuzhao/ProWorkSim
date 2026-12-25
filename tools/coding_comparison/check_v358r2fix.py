"""Exercise the real SDK detector and the historical interrupted event prefix offline."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys

from check_v358r1 import Closing, answer, check_surface, task, run
from native_v358r2 import runner, ART
from proworksim_coding.linked_views import build
from proworksim_coding.artifacts import Registry


def replay():
    iid = "sympy__sympy-19495"
    data = runner.DATA / "runs/local-v358r2a/generation/D" / iid
    public = runner.base.public_task(runner.CODE / runner.read(ART / "a.json")["panel"], iid)
    events = runner.read(data / "timeline.json")
    assert (
        events[213]["status"] == "DELIVERY_BLOCKED" and events[354]["event_type"] == "wait_expired"
    )
    snapshots = {}
    for n in (214, 339, 355, 356):
        graph = build(public, events[:n], Registry())
        snapshots[n] = graph["organization"]["active"]
        if n == 339:
            for view, expected in (("organization", "AS:P1"), ("task", "P1")):
                assert any(
                    r["type"] == "DEPENDS_ON" and r["target"] == expected
                    for r in graph[view]["edges"]
                )
        if n != 356:
            assert snapshots[n]["A"] == "AS:P1"
    assert snapshots[355]["B"] == "AS:P7" and not snapshots[356]
    return snapshots


class Loop(Closing):
    def __init__(self, refuse):
        super().__init__(refuse)
        self.used = 0

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        check_surface(wire)
        assert self.calls[m] < 15
        if self.calls[m] == 1:
            return answer("terminal", dict(command="echo '# fixture' >> django/forms/fields.py"))
        if [t["function"]["name"] for t in wire["tools"]] == ["finish"]:
            if self.refuse:
                reply = answer("finish", dict(message="unused"))
                reply["choices"][0].update(
                    finish_reason="stop",
                    message=dict(role="assistant", content="I decline to submit."),
                )
                return reply
            return answer("finish", dict(message="Fixture only."))
        return answer("terminal", dict(command="echo repeated"))


def control(refuse):
    model = Loop(refuse)
    path = Path(sys.argv[1]) / ("decline" if refuse else "accept")
    term = run(task("django__django-11880", "S"), "S", model, path)
    events = runner.read(path / "timeline.json")
    assert sum(e["event_type"] == "stuck_review" for e in events) == 1
    assert sum(e["event_type"] == "delivery_choice" for e in events) == 1
    assert term["finished"] == term["explicit_finish"] == (not refuse)
    assert "Stuck pattern detected" in (path / "A.log").read_text()
    return dict(
        scripted=True,
        repeat_detected=True,
        offered_once=True,
        declined=refuse,
        delivery=term["delivery_status"],
    )


if __name__ == "__main__":
    states = replay()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(control, [False, True]))
    print(json.dumps(dict(active=states, controls=results, model_calls=0), indent=2))
