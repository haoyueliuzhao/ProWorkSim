"""Exercise the actual OpenHands/actor boundary, including the voluntary second finish."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import json

from check_v35610 import (
    FeedbackProbe,
    Script,
    answer,
    execute,
    task as old_task,
    control as fixture,
    check_test,
)


def task(iid, group):
    return dict(old_task(iid, group), work_gap=True, run_id=f"v356r11/{group}/{iid}")


class GapProbe(FeedbackProbe):
    def __call__(self, m, wire):
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            assert (
                "owner_recent_actions" not in state and state["unresolved_work"]["open_questions"]
            )
        return super().__call__(m, wire)


def control(root, group, real=None):
    return fixture(root, group, real, task_factory=task, probe_class=GapProbe)


def empty(root):
    class Empty(Script):
        def __call__(self, m, wire):
            self.calls[m] += 1
            self.used += 100
            assert self.calls[m] <= 2
            if self.calls[m] == 2:
                assert "Your checkout has no changes" in json.dumps(wire)
            return answer("finish", dict(message="deliberately unchanged"))

    term, t = execute(task("django__django-11880", "S"), "S", Empty(), root / "empty")
    events = [
        e["event_type"]
        for e in t.events
        if e["event_type"] in ("owner_seal", "empty_finish_reminder")
    ]
    assert term["finished"] and events == ["empty_finish_reminder", "owner_seal"], events
    return events


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=False)
    with ThreadPoolExecutor(3) as pool:
        test = pool.submit(check_test, root, task_factory=task, timeout="120")
        twice = pool.submit(empty, root)
        rows = list(pool.map(lambda k: control(root, k), ["D", "F", "S"]))
        outcome = test.result()
        assert outcome["arguments"][1]["seconds"] == 90
        reminders = twice.result()
    assert rows[0]["initial"] == rows[1]["initial"]
    assert (
        len({r["system"]["A"] for r in rows})
        == len({tuple(r["base_tools"]["A"]) for r in rows})
        == 1
    )
    out = Path(__file__).resolve().parents[2] / "artifacts/local-v35611/sdk.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(
        json.dumps(dict(rows=rows, public_test=outcome, empty=reminders, model_calls=0), indent=2)
        + "\n"
    )
    print([r["decisions"] for r in rows], outcome["tests"], reminders)
