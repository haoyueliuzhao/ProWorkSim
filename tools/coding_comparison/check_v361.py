"""Scripted SDK handoff: check the actual organization prompt and receipt of a patch."""

import json
import sys
from pathlib import Path

from check_v360 import Exercise, answer, check_surface, r, run, ART


class Trial(Exercise):
    product_review = True

    def __call__(self, m, wire):
        if m == "OSA":
            self.used += 100
            self.calls[m] += 1
            state = json.loads(wire["messages"][1]["content"])
            if any(e["kind"] == "sdk_stuck" for e in state["trigger"]):
                tool = next(
                    t["function"] for t in wire["tools"] if t["function"]["name"] == "REVISE"
                )
                assert (
                    not {"verification", "responsibility", "expected_output", "objective"}
                    & tool["parameters"]["properties"].keys()
                )
                self.transfer = True
                return answer(
                    "REVISE", dict(product="patch", requirement_refs=["R1"], input_refs=["issue"])
                )
            return answer("KEEP", {})
        state = check_surface(wire)
        if state.get("primary_implementer") == "B" and m == "B":
            assert state["assignment"]["product"] == "patch"
            assert "changed patch" in state["assignment"]["expected_output"]
        return super().__call__(m, wire)


if __name__ == "__main__":
    panel = r.read(ART / "b.json")["panel"]
    t = r.base.public_task(r.CODE / panel, "sympy__sympy-21612")
    model = Trial()
    folder = Path(sys.argv[1])
    term = run(t, "D", model, folder)
    assert term["finished"] and model.sent and model.resumed
    assert "v360 marker" in r.read(folder / "prediction.json")["model_patch"]
    print(
        json.dumps(
            dict(scripted=True, model_calls=0, patch_contract=True, integrated=True, finished=True),
            indent=2,
        )
    )
