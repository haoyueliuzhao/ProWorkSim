"""Scripted SDK controls in real workspaces, independent of online outcomes."""

import json
from pathlib import Path
import sys
from check_inbox_v367r1 import Inbox
from check_v364 import Demo, r, run, answer, check_surface, Paused, take_boundary
from proworksim_coding import stage_prompt

ART = r.CODE / "artifacts/local-v368"


class Team(Inbox):
    def __init__(self, arm):
        super().__init__()
        self.arm = arm
        self.receipts = 0

    def __call__(self, m, wire):
        audit = wire["_audit"]
        if m == "OSA":
            self.used += 100
            self.calls[m] += 1
            if self.calls[m] == 1:
                return answer(
                    "ADD_MEMBER",
                    {
                        "assignments": [
                            {"job": "compatibility", "input_case": "issue"},
                            {"job": "cause", "input_case": "issue"},
                        ]
                    },
                )
            state = json.loads(wire["messages"][1]["content"])
            assert "progress" in state["members"]["A"]
            return answer("KEEP", {})
        state = check_surface(wire)
        if self.arm == "D2":
            assert wire["messages"][-1]["content"].count("Current objective:") == 1
            assert state["primary_goal"] == audit["phase"]
            if m != "A" and not self.calls[m]:
                assert not state["assigned_inputs"] and not stage_prompt.visible(wire)
            if m == "A" and state["capabilities"]["replies"]:
                self.receipts += 1
        return super().__call__(m, wire)


class Empty(Demo):
    def __init__(self, refuse=False):
        super().__init__("S")
        self.refuse = refuse

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        if n == 1:
            self.used = 4800000
            return answer("terminal", dict(command="echo '# owner' >> django/db/models/base.py"))
        assert {x["function"]["name"] for x in wire["tools"]} == {"finish", "decline"}
        if self.refuse:
            assert n == 2
            return answer("decline", dict(reason="not verified"))
        if n == 2:
            blank = answer("finish", {})
            blank["choices"][0].update(
                message={"role": "assistant", "content": None}, finish_reason="stop"
            )
            return blank
        assert n == 3 and "Last response was empty" in str(wire)
        return answer("finish", dict(message="explicit scripted delivery"))


class Cache(Demo):
    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        if n == 1:
            return answer("terminal", dict(command="echo '# cache' >> django/db/models/base.py"))
        if n in (2, 3):
            return answer("public_test", dict(mode="compare", target="from_db_value"))
        assert n == 4
        return answer("finish", dict(message="scripted check"))


if __name__ == "__main__":
    target = Path(sys.argv[1])
    case = sys.argv[2]
    source = r.CODE / "artifacts/local-v366/panel.json"
    public = r.base.public_task(source, "django__django-14007")
    if case in ("D0", "D2", "F3"):
        model = Team(case)
        public = r.base.public_task(
            r.CODE / r.read(r.CODE / "artifacts/local-v362/protocol.json")["panel"],
            "sympy__sympy-20590",
        )
        term = run(public, case, model, target)
        assert term["finished"] and model.attachment and model.replied
        if case == "D2":
            assert model.receipts
    elif case == "cache":
        model = Cache("S")
        model.pause_after = 2
        try:
            run(public, "S", model, target)
        except Paused:
            pass
        else:
            raise AssertionError("no checkpoint")
        old = model
        model = Cache("S")
        boundary = take_boundary(target, public, "S", model)
        model.calls = old.calls
        target = target.with_name(target.name + "-continued")
        term = run(public, "S", model, target, boundary=boundary)
        events = r.read(target / "timeline.json")
        assert sum(e["event_type"] == "check_result" and bool(e.get("tests")) for e in events) == 1
        assert (
            sum(
                e["event_type"] == "public_test_arguments" and e["status"] == "reused"
                for e in events
            )
            == 1
        )
        assert term["finished"]
    else:
        assert case in ("blank", "decline")
        model = Empty(case == "decline")
        term = run(public, "S", model, target)
        assert term["finished"] == (case == "blank") and model.calls["A"] == (
            3 if case == "blank" else 2
        )
    record = dict(
        case=case,
        scripted=True,
        inference_calls=0,
        status=term["delivery_status"],
        calls=model.calls,
    )
    r.write(ART / f"sdk-{case}.json", record)
    print(record)
