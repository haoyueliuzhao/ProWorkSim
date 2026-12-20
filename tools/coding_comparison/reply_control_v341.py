"""Check the two v341 follow-up corrections with a restored, isolated B8 actor."""

import json
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "tools"), str(ROOT / "src")]
from check_v339 import answer, DEFAULT_MODEL
from points_v341 import point, ART, old
from proworksim_coding.actor import Actor
from proworksim_coding.continuation import worker_turn


def check():
    t, left = point("B8")
    state = json.loads((old.SAVE / "B8" / "B.json").read_bytes())["state"]
    path = state["inbox"] + "/" + next(iter(state["files"]))
    calls = []

    def model(m, w):
        assert m == "B" and len(calls) < 3
        ctx = json.loads(w["messages"][-1]["content"].split("\n")[2])
        assert "F6" not in ctx["pending_handoffs"] and "F6" not in ctx["public_versions"]
        assert ctx["public_versions"]["F8"]["recipient"] == "B"
        props = next(
            x["function"]["parameters"]["properties"]
            for x in w["tools"]
            if x["function"]["name"] == "share"
        )
        assert "F6" not in props["reply_to"]["enum"] and "F8" in props["reply_to"]["enum"]
        calls.append(m)
        if len(calls) == 1:
            return answer("terminal", dict(command="git apply " + path + " 2>&1"))
        if len(calls) == 2:
            return answer("share", dict(recipient="A", message="wrong reference", reply_to="F6"))
        assert "No delivery. reply_to" in str(w["messages"])
        return answer("share", dict(recipient="A", message="correct reference", reply_to="F8"))

    with TemporaryDirectory() as folder:
        actor = Actor(t.task, "B", True, Path(folder), DEFAULT_MODEL)
        try:
            old.restore(actor, state)
            for i in range(3):
                r = worker_turn(actor, t, "B", [], model, None)
                t.step(dict(r, member="B"))
                if i == 0:
                    assert r["apply_digest"] == Path(path).stem and r["after"] == t.current["A"]
                    assert t.receipts("B", r["after"], t.last_action["B"], "adopted")
                elif i == 1:
                    assert not r["outbox"]
                else:
                    assert r["outbox"][0]["details"]["reply_to"] == "F8"
        finally:
            actor.close()
    assert t.messages["F6"]["seen"] is None and t.messages["F6"]["recipient"] == "D"
    return dict(
        key="B8",
        scripted_requests=len(calls),
        real_model_calls=0,
        orphan_preserved=True,
        orphan_in_worker_todo=False,
        misdirected_reply_rejected=True,
        correct_reply_queued=True,
        redirected_patch_matched=True,
    )


if __name__ == "__main__":
    os.umask(0o077)
    result = check()
    (ART / "post-run-control.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
