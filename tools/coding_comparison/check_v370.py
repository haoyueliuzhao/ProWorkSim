"""Scripted OpenHands exchange. Exercise the final wire and executor, not a grading run."""

from pathlib import Path
import json
import sys
from check_v369 import Exchange, check_surface, r, run


class ReturnProbe(Exchange):
    handback = 0
    observed = False

    def __call__(self, m, wire):
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            if not self.revised and any(
                c["member"] == "C" and c["cases"] and c["status"] == "passed"
                for c in state["checks"]
            ):
                progress = state["members"]["C"]["progress"]
                assert progress["last_check"]["status"] == "passed"
                self.observed = True
        elif m in ("B", "C"):
            state = check_surface(wire)
            if not self.calls[m]:
                assert "other_active_directions" not in state
                assert "work_progress" not in state
            if state.get("primary_goal") == "return":
                assert state["report_due"] and state["capabilities"]["share"]
                assert wire["messages"][-1]["content"].count("Current objective:") == 1
                self.handback += 1
            if m == "B" and self.calls[m] == 2:
                assert state["primary_goal"] == "return", state["primary_goal"]
                assert state["work_progress"]["last_check"]["status"] == "passed"
                assert state["work_progress"]["last_check"]["comparison"] == "single"
            elif m == "B" and self.calls[m] == 3:
                assert state["primary_goal"] != "return"
        return super().__call__(m, wire)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    arm = sys.argv[2]
    assert arm == "D2"
    model = ReturnProbe(arm)
    task = r.base.public_task(r.CODE / "artifacts/local-v366/panel.json", "django__django-14007")
    result = run(task, arm, model, folder)
    assert (
        result["finished"] and model.returned and model.cleared and model.handed and model.observed
    )
    rec = dict(
        scripted=True,
        real_sdk=True,
        model_calls=0,
        handback_goals=model.handback,
        observed_check=model.observed,
        owner_received=model.returned,
        cleared=model.cleared,
        handoff=model.handed,
        scored=False,
    )
    r.write(r.CODE / "artifacts/local-v370/sdk.json", rec)
    print(rec)
