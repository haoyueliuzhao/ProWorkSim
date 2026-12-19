"""r7 SDK control: reject an absent file, grant exactly one correction and follow the fix."""

from pathlib import Path
import sys
import json
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repair_cycle import Negative, A, B, sdk
from proworksim import software_team_v333r5 as revised

OUT = Path(__file__).resolve().parents[2] / "artifacts" / revised.VERSION


class Correction(Negative):
    team = revised
    rejected = False

    def action(self, member, wire):
        if self.phase == 4 and member == B:
            ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
            order = ctx["repair_order"]
            assert order["editor"] == B and order["evidence"][0]["patch"] == "patch-1"
            if not self.rejected:
                self.rejected = True
                return sdk.choose(wire, True, "read_file", dict(path="sampl.py"))
            assert (
                order["correction"] == "pending"
                and "sample.py" in order["recovery"]["existing_paths"]
            )
        return super().action(member, wire)

    def control_dynamic(self, w, rt, result, strategy, root):
        obs = self.prepare(w, rt, strategy, root)
        actions = []
        decisions = {}
        for _ in range(30):
            selection = rt.select_next()
            o = rt.step()
            reply = o.get("response") or {}
            tool = (o.get("decision") or {}).get("action")
            if not reply.get("ok"):
                assert (
                    tool == "read_file"
                    and reply["error"]["rejection"]["code"] == "source_path_not_found"
                ), str(o)[:600]
            if tool != "list_files":
                actions.append(
                    dict(
                        tool=tool,
                        member=o["worker_id"],
                        ok=reply["ok"],
                        selection=selection["selection_basis"],
                    )
                )
            if self.phase in (2, 4) and self.phase not in decisions:
                rec, _ = self.decide(w, rt, strategy, obs)
                assert self.pick(rec["completed"])
                decisions[self.phase] = rec["completed"]
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED"
        order = rt.roles[B]["repair_order"]
        assert (
            order["correction"] == "consumed" and order["stage"] == "original_failures_rechecked"
        ), order
        assert order["publication"]["patch"] == "patch-2"
        assert w._bundle(A)[2]["included_patch_ids"] == ["patch-2"]
        assert sum(x["selection"] == "correct_repair_arguments" for x in actions) == 1
        sdk.local.dump(
            OUT / "correction.json",
            dict(
                scripted=True,
                terminal="DELIVERED",
                actions=actions,
                decisions=decisions,
                order=order,
            ),
        )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v330r2"
    dump = sdk.local.dump
    with patch.object(sdk.local, "dump", lambda path, data: dump(OUT / path.name, data)):
        sdk.sdk.test("Q", submit=True, scenario=Correction())
