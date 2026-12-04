"""Public evidence, closeout, and ordinary-case controls on the original immutable worlds."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, read, save
from audit_osa_closeout_v271 import FrozenStore, frozen_world, PROJECT
from proworksim.tool_outcomes import ToolRejection
from proworksim.software_repair_verification import objective
from verify_public_repair_probe import ART, PRIOR, TASK, GOAL


def run():
    originals = read(PRIOR / "engineering/protocol.json")["cases"]
    controls = []
    for t in originals:
        original = read(PRIOR / "engineering/live" / (t + ".json"))
        ep = ROOT / original["episode"]
        world = frozen_world(ep, originals[t]["row"])
        assert isinstance(world.store, FrozenStore)
        view = world.final_validation("member_001")
        assert "repair_verification" not in view
        if t != TASK:
            assert view["stage"] == "SUBMITTED"
            assert world._action_delivery_readiness("member_001", PROJECT)["terminal"]
        controls.append(
            dict(task=t, normal_stage=view["stage"], independent_experiment_status_unchanged=True)
        )
    spec = read(PRIOR / "engineering/helper-qualification-r2/protocol.json")["cases"][TASK]
    world = frozen_world(ROOT / spec["episode"], dict(spec["row"], repair_verification=GOAL))
    assert world.repair_verification_goal == objective(dict(spec["row"], repair_verification=GOAL))
    ready = world._action_delivery_readiness("member_001", PROJECT)
    assert not ready["ready_to_submit"] and ready["state"] == "REPAIR_VERIFICATION_OPEN"
    rejections = []
    for tool, args in (
        ("submit_integration", {}),
        ("complete_work", {"task_id": "work_root", "patch_id": "ignored"}),
    ):
        try:
            getattr(world, "_action_" + tool)("member_001", PROJECT, **args)
        except ToolRejection as err:
            assert err.rejection["code"] == "repair_verification_open", (tool, err)
            rejections.append(dict(tool=tool, reason=err.rejection["code"]))
        else:
            raise AssertionError("An unqualified completion was accepted")
    save(
        ART / "contract-control.json",
        dict(
            passed=True,
            ordinary=controls,
            explicit_readiness=ready["state"],
            rejections=rejections,
            model_calls=0,
        ),
    )


if __name__ == "__main__":
    run()
