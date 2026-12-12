"""Unpaid isolated rerun of the three recorded public test commands, no model/score."""

from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_receipt_join_v310_2 import Actor, folder, task, old, prep


def test():
    row = next(x for x in old.read(prep.PLAN)["rows"] if x["instance_id"] == task)
    ep = folder.parent
    out = []
    with TemporaryDirectory(dir=prep.GEN / "scratch") as tmp:
        actor = Actor(row, Path(tmp) / "actor")
        try:
            actor.start()
            actor.bind_deadline(SimpleNamespace(hard_at=actor.hard_at))
            actor.world = SimpleNamespace(live_members=lambda: ("member_001", "member_002"))
            for i in (1, 2, 3):
                req = old.read(ep / "public-test-rpc" / f"test-{i:04}" / "request.json")
                actor.world.scheduled_member = who = req["actor_id"]
                ref = req["source_reference"]
                saved = (
                    ep
                    / "prepared/world/control/versions"
                    / ref["object_id"]
                    / ref["version_id"]
                    / (who + ".json")
                )
                bundle = old.read(saved)
                response = actor.test(
                    files=bundle["files"],
                    entry_metadata=bundle["entry_metadata"],
                    request={**req, "hard_deadline_monotonic": actor.task_deadline},
                )
                ctr = response["execution"]
                assert ctr["command_executed"] and ctr["input_tree_sha256"] == req["tree_sha256"]
                assert response["counts"]["collected"] == len(actor._cases) > 0
                if i <= 2:
                    original = old.read(folder / "rpc" / f"{3 * (i + 1):04}-response.json")[
                        "result"
                    ]
                    assert response["counts"] == original["counts"]
                out.append(
                    dict(
                        member=who,
                        call=i,
                        source=ref,
                        tree=req["tree_sha256"],
                        request=old.digest(
                            ep / "public-test-rpc" / f"test-{i:04}" / "request.json"
                        ),
                        counts=response["counts"],
                        stream_count=len(actor._cases),
                        chain_head=actor._head,
                    )
                )
        finally:
            actor.close()
        report = dict(
            rows=out,
            task=task,
            model_calls=0,
            score_changes=0,
            cleanup=old.read(Path(tmp) / "actor/cleanup.json"),
        )
        old.save(prep.DEST / "transport-control.json", report)
        print(report)


if __name__ == "__main__":
    test()
