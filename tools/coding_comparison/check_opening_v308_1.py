"""Check all recovered plans against the actual worker projection without another API call."""

from pathlib import Path
import sys
import json
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_opening_v308_1 as replay
from prepare_v308 import old
from prepare_v308 import DEST as ORIGINAL, PANEL, pilot, prev
from proworksim import software_coordination_v308 as mod


def check():
    out = []
    for row in old.read(PANEL)["rows"]:
        pk = old.bind(old.packet, DEST=ORIGINAL)(row)
        iid = row["instance_id"]
        rec = old.read(replay.DEST / "openings" / (iid + ".json"))
        plan = rec["graph"]
        _, ops = pilot.opening.compile_plan(pk, plan)
        # Use the same two-package activation shape as the three native SDK controls.
        graph = deepcopy(
            old.read(next((prev.GEN / "A").glob("*/episode/opening-contract.json")))["receipt"][
                "after"
            ]
        )
        for p in plan["packages"]:
            own = graph["work"][p["id"]]
            assert own["owner"] == p["owner"]
            own["expected_product"] = p["product"]
        hashes = {}
        for actor in plan["members"]:
            projected = pilot.former.worker_view(pk, plan, actor, graph["version"])
            views = {}
            for arm in ("A", "B", "C"):
                # The paired worker-render function is identical in B and C.
                wire = dict(
                    messages=[
                        dict(role="system", content="baseline"),
                        dict(role="user", content=json.dumps(projected)),
                    ]
                )
                render = old.bind(mod.pair.render, role_text=mod.role_text)
                render(
                    wire,
                    graph,
                    actor,
                    "worker",
                    "A" if arm == "A" else "D",
                    5000000 - rec["tokens"],
                    dict(object_id="fixture", version_id="v1"),
                )
                shown = json.loads(wire["messages"][1]["content"])
                for package in projected["own_packages"]:
                    current = next(q for q in shown["own_packages"] if q["id"] == package["id"])
                    assert (
                        current["product"] == package["product"]
                        and current["check"] == package["check"]
                    )
                views[arm] = old.identity(wire)
            assert views["B"] == views["C"] and views["A"] != views["B"]
            hashes[actor] = views
        out.append(
            dict(
                task=iid,
                graph=rec["graph_hash"],
                operations=[o["operation"] for o in ops],
                projected=hashes,
            )
        )
    old.freeze_file(replay.DEST / "projection.json", dict(model_calls=0, checks=out))


if __name__ == "__main__":
    check()
