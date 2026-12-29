"""Scripted real SDK, no model. Synthetic attribute and test only in disposable trees."""

from pathlib import Path
import sys
import json
from check_v369 import Exchange, Demo, run, r, answer, check_surface
from proworksim_coding.pool import Paused, take_boundary
from proworksim_coding import closure


class Probe(Demo):
    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert m == "A" and n <= 5
        check_surface(wire)
        if n == 1:
            return answer(
                "terminal",
                dict(
                    command="""echo 'pws_probe = True' >> django/__init__.py && printf '%s\\n' 'import unittest, django' 'class Probe(unittest.TestCase):' '    def test_feature(self):' '        self.assertTrue(getattr(django, "pws_probe", False))' > tests/from_db_value/test_pws.py"""
                ),
            )
        if n in (2, 3):
            fn = next(
                x["function"] for x in wire["tools"] if x["function"]["name"] == "public_test"
            )
            assert "R1" in fn["parameters"]["properties"]["requirement"]["enum"]
            return answer(
                "public_test",
                dict(mode="compare", target="tests/from_db_value/test_pws.py", requirement="R1"),
            )
        return answer("finish", dict(message="synthetic probe"))


def check(root):
    task = r.base.public_task(r.CODE / "artifacts/local-v366/panel.json", "django__django-14007")
    d = root / "before"
    model = Probe("S")
    model.pause_after = 2
    try:
        run(task, "S", model, d)
    except Paused:
        pass
    else:
        raise AssertionError("missed pause")
    restart = Probe("S")
    restart.calls = model.calls
    saved = take_boundary(d, task, "S", restart)
    term = run(task, "S", restart, root / "after", boundary=saved)
    assert term["finished"] and term["tokens"] == restart.used and restart.used >= 400
    ev = r.read(root / "after/timeline.json")
    rows = [e for e in ev if e["event_type"] == "check_result" and e.get("method") == "compare"]
    assert len(rows) == 1 and any(
        e["event_type"] == "public_test_arguments" and e["status"] == "reused" for e in ev
    ), str(rows)[:680]
    row = closure.receipt(rows[0], task["base_tree"])
    assert row and row["signal"] == "failed_to_passed" and row["intended_requirement"] == "R1", str(
        rows
    )[:700]
    ex = Exchange("D0")
    assert run(task, "D0", ex, root / "exchange")["finished"] and ex.handed and ex.returned
    events = r.read(root / "exchange/timeline.json")
    closed = [e for e in events if e["event_type"] == "assignment_result"]
    assert closed and all(e["handoff"] and "tools" in e["handoff"] for e in closed)
    print(
        json.dumps(
            dict(
                scripted=True,
                model_calls=0,
                scored=False,
                probe=row,
                restored=True,
                cached=True,
                reassigned_received=ex.handed,
                report_received=ex.returned,
                closed=[e["reason"] for e in closed],
            )
        )
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]))
