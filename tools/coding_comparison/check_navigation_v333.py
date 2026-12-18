"""Reproduce an interrupted locate_work call on a synthetic SDK tree, without sampling."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import check_coding_surface as sdk
from proworksim.software_project_relations_v223_1 import Projection, synchronize

ROOT = sdk.local.ROOT
OUT = ROOT / "artifacts/local-v333r1/navigation-control.json"


class Navigation(sdk.AddFourth):
    located = False

    def action(self, member, wire):
        if member == sdk.team.D and not self.located:
            self.located = True
            return sdk.choose(wire, True, "locate_work", self.request)
        return super().action(member, wire)

    def control_dynamic(self, w, rt, result, strategy, root):
        step = rt.step
        self.calls = []

        def run():
            o = step()
            if (o.get("decision") or {}).get("action") == "locate_work":
                response = o["response"]
                assert response["ok"], response.get("error")
                self.calls.append(
                    dict(member=o["worker_id"], ok=True, source=response["result"]["source_id"])
                )
            return o

        with patch.object(rt, "step", run):
            super().control_dynamic(w, rt, result, strategy, root)
        assert len(self.calls) == 1
        with patch.object(w, "_action_dynamic_status", side_effect=AssertionError("stale view")):
            p = Projection(sdk.team.D)
            graph = synchronize(p, w, [])
            anchors = [r for r in graph["relations"] if r["kind"] == "requirement_work"]
            assert anchors and all(r["visible_to"] == sdk.team.D for r in anchors)
            assert synchronize(p, w, [])["graph_id"] == graph["graph_id"]
            self.anchors = len(anchors)


if __name__ == "__main__":
    episode = ROOT / "runs/local-v333r1/generation/Q-D/pydata__xarray-7233/episode"
    failure = json.loads((episode / "boundary.json").read_bytes())["outcomes"][-1]
    assert (
        failure["decision"]["action"] == "locate_work"
        and failure["response"]["error"]["message"] == "'work'"
    )
    scenario = Navigation()
    scenario.request = failure["decision"]["arguments"]
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v333r1"
    sdk.local.configure("Q")
    with (
        TemporaryDirectory() as path,
        patch.object(sdk, "DEST", Path(path)),
        patch.object(sdk.local, "dump", lambda *a: None),
    ):
        sdk.sdk.test("Q", submit=True, scenario=scenario)
    OUT.write_text(
        json.dumps(
            dict(
                scope="Scripted SDK on synthetic tree. Original failed arguments; no inference.",
                query=scenario.request,
                successful=scenario.calls,
                anchors=scenario.anchors,
                terminal="DELIVERED",
            ),
            indent=2,
        )
        + "\n"
    )
