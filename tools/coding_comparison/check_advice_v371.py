"""Prove that one relevant item reaches OSA, yet never becomes a worker instruction."""

from pathlib import Path
import sys
import json
from check_v369 import Exchange, run, r


class Advice(Exchange):
    lessons = [
        dict(
            id="synthetic-371",
            trigger="new_candidate",
            action="fixture_sample",
            expected="fixture_expected",
            unless="fixture_limit",
        )
    ]
    sent = 0

    def __call__(self, member, wire):
        if member == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            if "new_candidate" in state["progress_view"]["signals"]:
                assert state["experience"] == self.lessons
                self.sent += 1
            else:
                assert "experience" not in state
        else:
            assert "fixture_sample" not in str(wire["messages"])
        return super().__call__(member, wire)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    task = r.base.public_task(r.CODE / "artifacts/local-v366/panel.json", "django__django-14007")
    model = Advice("D0")
    term = run(task, "D0", model, folder)
    ev = r.read(folder / "timeline.json")
    windows = [e for e in ev if e.get("experience_ids")]
    assert term["finished"] and model.sent >= len(windows) > 0
    print(
        json.dumps(
            dict(
                scripted=True,
                model_calls=0,
                scored=False,
                windows=len(windows),
                osa_requests_with_advice=model.sent,
                worker_exposures=0,
                unmatched_exposures=0,
            )
        )
    )
