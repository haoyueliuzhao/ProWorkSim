"""Small no-inference OpenHands controls for the active coding workflow."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_local_v318 as sdk
import check_local_v329 as earlier
import local_inference_v318 as local
import local_tools_v320 as tools
from proworksim import software_team_v329 as team

OUT = local.ROOT / "artifacts/worker-feedback-r1"


class Solo(earlier.Solo):
    text = "value = 3\n" + "# line\n" * 210
    cursor = None

    def control(self, w, rt, result):
        w.freeze_worker_graph()
        for index in range(4):
            rt.select_next()
            step = rt.step()
            r = step.get("response") or {}
            assert r.get("ok"), str(step)[:390]
            if index == 1:
                self.first = r["result"]
                self.cursor = self.first["continue_read"]["arguments"]
                assert len(self.first["text"].splitlines()) == 180
            if index == 2:
                assert self.first["text"] + r["result"]["text"] == self.text
        assert w.protocol()["terminal"] == "DELIVERED"

    def action(self, member, wire):
        assert member == team.A
        self.count += 1
        card = json.loads(wire["messages"][-1]["content"])
        ctx = card["decision_context"]
        assert "send_message" not in wire["messages"][0]["content"] and "message_routes" not in ctx
        if self.count == 1:
            return "replace_file", dict(path="sample.py", old="value = 1\n", new=self.text)
        assert ctx["before_submission"]["own_counted_runs"] == 0
        if self.count == 2:
            return "read_file", dict(path="sample.py", max_lines=500)
        if self.count == 3:
            return "read_file", self.cursor
        return "submit_integration", {}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v330r2"
    local.configure("Q")
    dump = local.dump
    for name, scenario in (("solo", Solo()), ("team", earlier.Trial())):

        def record(path, data):
            dump(OUT / (name + "-" + path.name), data)

        with patch.object(local, "dump", record):
            sdk.test("Q", submit=True, scenario=scenario)
        print("OK", name)
