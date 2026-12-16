"""Run the frozen world and verifier through real SDK/tool boundaries with scripted replies."""

from types import SimpleNamespace
from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as tool_policy
from check_local_v327 import Scenario, B
import check_local_v318 as sdk


def main():
    tool_policy.install(local, 0, max_replicas=4)
    local.VERSION = "local-v328r1"
    local.configure("Q")
    from proworksim import software_team_v328_1 as team

    class Challenge(Scenario):
        def control(self, w, rt, result):
            import run_team_v315 as base

            w.freeze_worker_graph()
            pk = dict(
                obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
                confirmed_prerequisites=[],
                candidate_member={"eligible": True},
                team_tokens=5000000,
            )
            base.r.pilot.opening.activate(w, rt, pk, base.r.base.graph(pk))
            for _ in range(16):
                rt.select_next()
                out = rt.step()
                rr = out.get("response") or {}
                if not rr.get("ok"):
                    err = rr["error"]["rejection"]
                    assert err["code"] == "replacement_not_unique", str(err)[:300]
                    self.hint = err["context"]["newline_hint"]
                    assert self.hint == dict(line=1, automatic_replacement=False)
                    assert w._bundle(B)[2]["files"]["sample.py"] == "value = 1\n"
                if w.protocol()["terminal"]:
                    break
            assert self.visible and self.received and w.protocol()["terminal"] == "DELIVERED"
            assert w._bundle("member_001")[2]["files"]["sample.py"] == "value = 3\n"

        def action(self, member, wire):
            if member == B and self.hint:
                self.visible |= "matches once starting at line 1" in str(wire["messages"])
            return super().action(member, wire)

    trial = Challenge(team.base)
    trial.visible = False
    trial.hint = None
    trial.ops[B].insert(
        1, ("replace_file", dict(path="sample.py", old=r"value = 1\n", new="value = 3\n"))
    )
    trial.team = SimpleNamespace(
        Strategy=team.Strategy, workflow=lambda s, spec, unused, n: team.workflow(s, spec, n)
    )
    # Keep the earlier scripted-control result separate.
    base = local.ROOT / "artifacts" / local.VERSION
    extra = base / "feedback"
    extra.mkdir(exist_ok=True)
    from unittest.mock import patch

    native_dump = local.dump

    def save_control(path, record):
        native_dump(extra / path.name if path.parent == base else path, record)

    with patch.object(local, "dump", save_control):
        sdk.test("Q", submit=True, scenario=trial)
    (extra / "hint.json").write_text(
        json.dumps(
            dict(
                hint=trial.hint,
                seen_in_next_input=trial.visible,
                unchanged_on_rejection=True,
                corrected_on_retry=True,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
