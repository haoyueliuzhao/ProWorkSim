"""Score only the last durable pre-interruption snapshot, outside the primary panel."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_v3569 import DATA, PANEL, base, read, write, digest  # noqa: E402

IID = "django__django-11749"
LABEL = "local-v356r11-snapshot"
OLD = DATA / "runs/local-v356r11/generation/S" / IID


def snapshot():
    events = read(OLD / "timeline.json")
    if events[-1]["status"] != "INTERRUPTED" or (OLD / "terminal.json").exists():
        raise ValueError("not an interruption")
    last = next(e for e in reversed(events) if e["event_type"] == "private_snapshot")
    patch = OLD / "patches" / (last["digest"] + ".diff")
    if digest(patch) != last["digest"] or last["project_version"] != events[-2]["project_version"]:
        raise ValueError("snapshot mismatch")
    return last, patch


if __name__ == "__main__":
    last, patch = snapshot()
    scorer = base.scorer()
    d = scorer.RUN / "generation" / LABEL / "S" / IID
    d.mkdir(parents=True, exist_ok=False)
    write(
        d / "prediction.json",
        dict(
            instance_id=IID, model_name_or_path="interrupt-snapshot", model_patch=patch.read_text()
        ),
    )
    write(
        d / "diagnostic.json",
        dict(
            source=last["event_id"],
            tree=last["project_version"],
            digest=last["digest"],
            submitted=False,
        ),
    )
    scorer.score(IID, "S", LABEL, LABEL, frozen_panel=PANEL)
