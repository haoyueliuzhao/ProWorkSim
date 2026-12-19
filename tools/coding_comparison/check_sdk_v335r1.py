"""Scripted end-to-end controls in the real local SDK. No network or generation."""

from pathlib import Path
import json
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_v334 as controls
from proworksim import software_team_v335r1 as team

OUT = Path(__file__).resolve().parents[2] / "artifacts" / team.VERSION / "sdk"


def decide(self, w, rt, strategy, observer):
    original = strategy.assess

    def validate(state, ask):
        def choose(wire, phase):
            assert wire["messages"][0]["content"] == team.PROMPT
            body = json.loads(wire["messages"][-1]["content"])
            assert set(body["decision_state"]) == {
                "project_state",
                "work_obligations",
                "independent_evidence",
                "resource_state",
                "organization_state",
            }
            fn = wire["tools"][0]["function"]
            assert fn["strict"]
            choice = next(k for k, c in body["choices"].items() if self.pick(c["operations"]))
            reply = dict(
                decision=dict(choice=choice, gain="verification", gap="uncovered obligation"),
                review=fn["parameters"]["properties"]["review"]["enum"][0],
            )
            if phase == "organization" and self.__class__ == controls.Join:
                reply["decision"]["gain"] = "none"
            return dict(
                choices=[
                    dict(
                        finish_reason="tool_calls",
                        message=dict(
                            tool_calls=[
                                dict(
                                    function=dict(name="organization", arguments=json.dumps(reply))
                                )
                            ]
                        ),
                    )
                ]
            )

        decision, trace = original(state, choose)
        assert trace[0]["structured_rejections"] == int(self.__class__ == controls.Join)
        assert trace[0]["organization_comparison"][-1]["capacity"] == "gap"
        return decision, trace

    with patch.object(strategy, "assess", validate):
        return super(controls.Dynamic, self).decide(w, rt, strategy, observer)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with (
        patch.object(controls, "OUT", OUT),
        patch.object(controls, "team", team),
        patch.object(controls.Dynamic, "decide", decide),
    ):
        controls.main()


if __name__ == "__main__":
    main()
