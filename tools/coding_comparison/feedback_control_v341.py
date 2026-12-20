"""Script the expected feedback sequence; no inference, no scoring."""

import json
import os
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "tools"), str(ROOT / "src")]
from check_v339 import answer, DEFAULT_MODEL
from points_v341 import point, ART, SAVE, old
from proworksim_coding.coordination_window import Window
from proworksim_coding.continuation import resume


class Script:
    model = DEFAULT_MODEL
    remaining = 1200000
    used = 0

    def __init__(self, b):
        self.members = []
        self.path = b["inbox"] + "/" + next(iter(b["files"]))

    def __call__(self, m, w):
        self.members.append(m)
        n = len(self.members)
        self.remaining -= 100
        self.used += 100
        current = json.loads(w["messages"][-1]["content"].split("\n")[2])
        assert current["coordination"]["review"]["recipient"] == "A"
        assert current["coordination"]["review"]["reviewer"] == "B"
        if n == 1:
            assert current["package"]["review_target"] == current["active_products"]["A"]["version"]
            return answer("terminal", dict(command="git apply " + self.path))
        if n == 2:
            assert current["current_tree"] == current["coordination"]["review"]["target"]
            return answer(
                "share",
                dict(
                    message="Applied for control. No test evidence.",
                    reply_to="F8",
                    disposition="adopted",
                ),
            )
        if n == 3:
            assert "[Finding F9" in str(w["messages"])
        assert n <= 5
        return answer("finish", dict(message="done"))


if __name__ == "__main__":
    os.umask(0o077)
    t, _ = point("B8")
    states = {
        m: json.loads((old.SAVE / "B8" / (m + ".json")).read_bytes())["state"] for m in t.package
    }
    ctrl = Window()
    script = Script(states["B"])
    result = resume(
        t, states, [], script, SAVE / ("control-" + uuid4().hex), "return_B", coordinator=ctrl
    )
    assert ctrl.state == "ACTIVE" and script.members == list("BBABA") and result["finished"]
    tail = t.events[t.events.index(next(e for e in t.events if e["event_type"] == "resume")) :]
    seq = {
        kind: next(e["event_id"] for e in tail if e["event_type"] == kind)
        for kind in (
            "proposal",
            "transition",
            "adopted",
            "sdk_delivery",
            "reported_reply",
            "presented",
            "export",
        )
    }
    assert (
        seq["proposal"]
        < seq["transition"]
        < seq["adopted"]
        < seq["reported_reply"]
        < seq["sdk_delivery"]
        < seq["presented"]
        < seq["export"]
    )
    assert any(e.get("reply_to") == "F8" and e["event_type"] == "presented" for e in tail)
    assert not any(e["event_type"] == "verified" for e in tail)
    data = dict(
        point="B8",
        scripted=True,
        model_calls=0,
        members=script.members,
        receipts=seq,
        assignment=ctrl.present,
        phase=ctrl.state,
        verified=False,
    )
    (ART / "sdk-control.json").write_text(json.dumps(data, indent=2) + "\n")
    print(data)
