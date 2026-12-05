"""Source-bound native sampling for new episodes only. Records never dispatch organization actions."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import identity, read, save
from proworksim.software_obligation_inconsistencies import observe
from proworksim.software_organization_evidence import project_action


class WindowRecorder:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.version = None
        self.recent = []
        self.previous_activity = None

    def remember(self, artifact, item):
        file = self.root / (artifact + "-" + identity(item) + ".json")
        if not file.exists():
            save(file, item)
        return file

    def after_action(self, world, step, outcome):
        event = project_action(outcome, step)
        version = world.control()["version"]
        self.recent = (self.recent + [event])[-8:]
        phases = []
        if step and step % 8 == 0:
            phases.append("fixed")
        if event["status"] == "refused" or event.get("test_passed") is False:
            phases.append("critical")
        if self.version is not None and version != self.version:
            phases.append("transition")
        self.version = version
        if phases:
            self.remember(
                "window",
                dict(
                    step=step,
                    modes=phases,
                    organization_version=version,
                    events=self.recent,
                    duration_basis="up to eight original worker opportunities; overlapping modes share this window",
                    native_decision_menu="available only if a separate decision snapshot was captured",
                ),
            )

    def at_decision(self, state, step, activity=None):
        hits = observe(state, activity=activity, previous_activity=self.previous_activity)
        if activity is not None:
            self.previous_activity = activity
        refs = {}
        for key in (
            "project_graph",
            "organization_graph",
            "obligation_graph",
            "resources",
            "candidates",
        ):
            if key in state:
                refs[key] = self.remember("object", state[key]).name
        self.remember(
            "decision",
            dict(
                step=step,
                id=state["decision_key"],
                refs=refs,
                candidates=hits,
                organization_activated=False,
                meaning="Timestamped decision input only. Later adoption and versioned validation must be independently linked.",
            ),
        )
