"""No inference. Real SDK publication, refusal, retry, handoff and submission checks."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy
import check_local_v318 as harness
from check_local_v324 import Scenario


class Trial(Scenario):
    def action(self, member, wire):
        body = json.loads(wire["messages"][-1]["content"])
        org = body["organization_context"]
        assert org["member_lifecycle"][member] == "ACTIVE"
        assert ("First explore independently" in wire["messages"][0]["content"]) == (
            self.arm in ("B", "D")
        )
        assert ("independent_evidence" in body["task_context"]) == (self.arm in ("C", "D"))
        assert "verification_review" in body["decision_context"]
        return super().action(member, wire)


if __name__ == "__main__":
    arm = sys.argv[1]
    key = "G" if arm == "G" else "Q"
    policy.install(local, 0)
    local.VERSION = "local-v325"
    local.configure(key)
    from proworksim import software_team_v325 as team

    test = Trial(key)
    test.dynamic = False
    test.arm = "C" if arm == "G" else arm
    test.team = SimpleNamespace(
        Strategy=team.Strategy,
        public_progress=team.public_progress,
        workflow=lambda strategy, spec, unused, limit: team.workflow(
            strategy, spec, test.arm, limit
        ),
    )
    folder = local.ROOT / "artifacts/local-v325"
    folder.mkdir(exist_ok=True)
    local.VERSION = "local-v325" if arm in ("A", "G") else "local-v325/" + arm
    (local.ROOT / "artifacts" / local.VERSION).mkdir(exist_ok=True)
    harness.test(key, submit=True, scenario=test)
