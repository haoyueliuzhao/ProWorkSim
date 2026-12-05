"""Capture member actions and pre-decision state on the native runtime path."""

from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptation_runtime as native
from organization_learning_v280 import identity, read, save
from proworksim import software_organization_evidence as evidence
from proworksim.software_organization_decision_transport import strategy_response


class DecisionHistory:
    def __init__(self, folder):
        self.folder = Path(folder) / "decision-evidence"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.events = {}
        self.action_file = self.folder / "actions.jsonl"
        if self.action_file.exists():
            import json

            for line in self.action_file.read_text().splitlines():
                event = json.loads(line)
                self.events[event["step"]] = event

    def observe(self, outcome, step):
        event = evidence.project_action(outcome, step)
        if step in self.events:
            if event != self.events[step]:
                raise ValueError("Two different native events at the same actor opportunity")
            return
        if self.events and step <= max(self.events):
            raise ValueError("Native events must preserve their opportunity order")
        native.append(self.action_file, event)
        self.events[step] = event

    def freeze(self, state, step):
        frame = evidence.before_decision([v for k, v in self.events.items() if k <= step], state)
        frame.update(
            decision_key=state["decision_key"],
            opportunity=step,
            project=identity(state["project_graph"]),
            work=identity(state["obligation_graph"]),
            definition="Observed actions and current native permissions up to the decision. Unobserved beliefs and message presentation remain unknown; archive request matching separately verifies actual exposure.",
        )
        file = self.folder / (identity([state["decision_key"], step]) + ".json")
        if file.exists():
            if read(file) != frame:
                raise ValueError("Predecision state changed at the same sealed boundary")
        else:
            save(file, frame)
        return frame


def generation(trail, observer_type, *, window_recorder=None, **limits):
    """Call the returned generator with observer_type set to the returned native observer."""
    history = DecisionHistory(trail.out)
    generator, _ = native.runtime_generate(trail, **limits)
    current = generator.__globals__["policy"]

    def state(world, runtime, facts, arm):
        public = current.public_state(world, runtime, facts, arm)
        history.freeze(public, runtime.opportunities)
        if window_recorder is not None:
            window_recorder.at_decision(public, runtime.opportunities)
        return public

    class Observed(observer_type):
        def observe(self, outcome, facts):
            history.observe(outcome, self.rt.opportunities)
            result = super().observe(outcome, facts)
            if window_recorder is not None:
                window_recorder.after_action(self.w, self.rt.opportunities, outcome)
            return result

    def assess(public, ask):
        def recorded(wire, phase):
            body = ask(wire, phase)
            reply = strategy_response(wire, body)
            if reply is not body:
                native.append(
                    history.folder / "strategy-channels.jsonl",
                    dict(
                        decision=public["decision_key"],
                        phase=phase,
                        wire=identity(wire),
                        response=identity(body),
                        channel=reply["organization_response_channel"],
                    ),
                )
            return reply

        return current.assess(public, recorded)

    policy = SimpleNamespace(**{**vars(current), "public_state": state, "assess": assess})
    return native.clone_function(generator, {**generator.__globals__, "policy": policy}), Observed
