"""Real isolated worker sessions. All responses scripted, no inference or grades."""

# ruff: noqa: E402
from pathlib import Path
import sys
import json
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
from check_v350 import Script, answer, opening, execute, public_task
from proworksim_coding.runtime_contract import check_surface
from proworksim_coding.reliability import FACTORS
from jsonschema import Draft7Validator


class Replay(Script):
    def __init__(self, arm, used):
        super().__init__(used)
        self.arm = arm
        self.reply = False

    def __call__(self, m, wire):
        for x in wire["tools"]:
            Draft7Validator.check_schema(x["function"]["parameters"])
        if m == "OSA":
            self.calls[m] += 1
            self.used += 100
            menu = {x["function"]["name"]: x["function"]["parameters"] for x in wire["tools"]}
            structure, schedule = FACTORS[self.arm]
            assert ("CHANGE" in menu) == structure
            assert ("next" in menu["KEEP"]["properties"]) == schedule
            if self.calls[m] > 1:
                return answer("KEEP", {})
            state = json.loads(wire["messages"][1]["content"])
            assert any("unique_peer_marker" in x["claim"] for x in state["evidence"])
            options = {"next": "A"} if schedule else {}
            if structure:
                options["team"] = [dict(member="B", check="entry")]
            return answer("CHANGE" if structure else "KEEP", options)
        state = check_surface(wire)
        result = super().__call__(m, wire)
        if m == "A" and not self.reply and state["capabilities"]["replies"]:
            self.reply = True
            return answer(
                "share",
                dict(recipient="B", message="Acknowledged.", reply_to="F1", disposition="checked"),
            )
        return result


def run():
    task = public_task(ROOT / "artifacts/local-v344/panel.json", "sphinx-doc__sphinx-8548")
    task["reliable"] = True
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        build = Script()
        point = opening(task, build, path / "open")
        assert build.calls == {"OSA": 1}
        records = {}
        for arm, (structure, schedule) in FACTORS.items():
            s = Replay(arm, build.used)
            term, t = execute(task, arm, s, path / arm, boundary=point)
            assert s.received and s.reply and term["delivery_status"] == "DELIVERED"
            if arm == "G00":
                first = s.first
            assert first == s.first
            edits = [e for e in t.events if e["event_type"] == "proposal"]
            assert bool(s.calls["OSA"]) == (arm != "G00")
            dims = edits[0]["structural"] if edits else []
            assert ("D5" in dims) == structure and ("D7" in dims) == schedule
            assert any(e["event_type"] == "reported_reply" for e in t.events)
            records[arm] = dict(
                calls=s.calls, first_change=dims, reply=True, status=term["delivery_status"]
            )
        return dict(scripted=True, opening=1, same_initial_context=True, arms=records)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
