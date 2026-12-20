"""Re-open the late handoff and exercise the real SDK using scripted decisions."""

import json
import sys
import os
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src"), str(Path(__file__).resolve().parent)]
from check_v339 import answer, DEFAULT_MODEL
from checkpoint_v340 import load_point, SAVE, ART
from proworksim_coding.continuation import resume


class Script:
    model = DEFAULT_MODEL

    def __init__(self):
        self.actions = []
        self.remaining = 1300000
        self.used = 0

    def __call__(self, m, wire):
        assert wire["messages"][-1]["content"].startswith("CURRENT ORGANIZATION")
        assert sum("CURRENT ORGANIZATION" in str(msg) for msg in wire["messages"]) == 1
        assert sum(msg["role"] == "system" for msg in wire["messages"]) == 1
        self.actions.append(m)
        assert len(self.actions) <= 5
        self.used += 100
        self.remaining -= 100
        if m == "B":
            assert "[Finding F8" in str(wire["messages"])
            if self.actions.count("B") == 1:
                return answer("terminal", {"command": "git status --short"})
            return answer(
                "share",
                dict(
                    message="scripted handoff only",
                    reply_to="F8",
                    disposition="checked",
                    requirement="R1",
                ),
            )
        if self.actions.count("A") > 1:
            assert "[Finding F9" in str(wire["messages"])
        return answer("finish", dict(message="end scripted check"))


class Channel:
    model = DEFAULT_MODEL
    used = 0
    remaining = 1200000

    def __init__(self):
        self.actions = []

    def __call__(self, m, wire):
        self.actions.append(m)
        self.used += 100
        self.remaining -= 100
        tools = {x["function"]["name"]: x["function"] for x in wire["tools"]}
        assert "request_channel" not in tools
        if self.actions == ["A"]:
            assert tools["share"]["parameters"]["properties"]["recipient"]["enum"] == ["C"]
            return answer(
                "share",
                dict(message="scripted version handoff", attach_patch=True, requirement="R1"),
            )
        if self.actions == ["A", "C"]:
            assert "[Finding F4" in str(wire["messages"])
            return answer(
                "share",
                dict(recipient="A", message="scripted reply", reply_to="F4", disposition="checked"),
            )
        if m == "C":
            return answer("finish", dict(message="finished review"))
        assert m == "A" and "[Finding F5" in str(wire["messages"])
        return answer("finish", dict(message="done"))


if __name__ == "__main__":
    os.umask(0o077)
    t, left = load_point("B8")
    model = Script()
    states = {m: json.loads((SAVE / "B8" / (m + ".json")).read_bytes())["state"] for m in t.package}
    result = resume(t, states, [], model, SAVE / ("smoke-" + uuid4().hex))
    assert result["finished"] and result["tree"] == states["A"]["candidate"]["tree"]
    assert model.actions[-2:] == ["B", "A"] and len(model.actions) == 4 and t.messages["F9"]["seen"]
    out = dict(
        scripted=True,
        no_inference=True,
        point="B8",
        first_batch=sorted(model.actions[:2]),
        reserved_order=model.actions[2:],
        seen=t.messages["F9"]["seen"],
        preserved=result["tree"],
    )
    t, left = load_point("B7")
    states = {m: json.loads((SAVE / "B7" / (m + ".json")).read_bytes())["state"] for m in t.package}
    model = Channel()
    result = resume(t, states, [], model, SAVE / ("smoke-" + uuid4().hex), "connect_A_C")
    assert (
        model.actions == ["A", "C", "A", "C", "A"]
        and result["finished"]
        and result["tree"] == states["A"]["candidate"]["tree"]
    )
    assert t.messages["F4"]["seen"] and t.messages["F5"]["seen"]
    out["channel_check"] = dict(
        point="B7",
        actions=model.actions,
        forward=t.messages["F4"]["seen"],
        reply=t.messages["F5"]["seen"],
    )
    (ART / "sdk-control.json").write_text(json.dumps(out, indent=2) + "\n")
    print(out)
