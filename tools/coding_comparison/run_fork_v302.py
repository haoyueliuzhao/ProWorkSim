"""Isolated remeasurement of the one prospectively captured v301 organization decision."""

import fcntl
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_lifecycle_v301 as old
from proworksim import software_osa_contract_v251 as coverage
from proworksim import software_sdk_resume_v203_3_2 as sdk

V = "osa-restored-pair-v302"
GEN = old.GEN.with_name(V)
DEST = old.DEST.with_name(V)
IID = "astropy__astropy-12907"
CUT = old.GEN / "O-Full" / IID / "episode/first-eligible"
MANIFEST = "98143c9127e446c7cb787edb29e618e8e5d93579a5ce4395d52c0c9a8faaed73"
call = old.bind(old.call, GEN=GEN, __file__=__file__)


def control():
    protocol = old.read(DEST / "fork-protocol.json")
    for path, expected in protocol["source_sha256"].items():
        if old.digest(old.ROOT / path) != expected:
            raise ValueError(f"Frozen fork input changed: {path}")
    boundary = old.read(CUT / "boundary.json")
    state, manifest = sdk.read(CUT / "checkpoint")
    assert boundary["step"] == protocol["step"] == 62
    assert manifest["identity"] == boundary["manifest"] == MANIFEST
    opening = old.read(CUT.parents[1] / "opening.json")
    remaining = (
        old.TEAM
        - manifest["prefix_tokens"]
        - opening["tokens"]
        - old.read(CUT / "eligibility.json")["prefix_osa_tokens"]
    )
    assert remaining == boundary["remaining_team_tokens"] == 1431217
    before = state["control_state"]["lifecycle_observer"]["progress"]

    def restore(saved):
        observer = coverage.Progress()
        observer.restore_checkpoint(saved)
        return observer

    keep, adapt = restore(before), restore(before)
    steps = ("complete_work", "fix_patch", "run_tests", "handoff_patch", "submit_integration")
    for step, action in enumerate(steps, start=63):
        actor = "member_001"
        counter = "executed_tests" if action == "run_tests" else action
        start = before["counts"][actor].get(counter, 0)
        keep.observe(
            step,
            dict(
                worker_id=actor,
                decision=dict(action=action),
                response=dict(ok=True, result=dict(executed=True)),
            ),
        )
        assert keep.counts[actor][counter] == start + 1
    assert sdk.json_attrs(adapt) == before and keep.counts["member_003"]["fix_patch"] == 0
    second = restore(sdk.decode(sdk.encode(sdk.json_attrs(keep))))
    assert vars(second) == vars(keep)
    second.observe(
        68,
        dict(worker_id="member_003", decision=dict(action="complete_work"), response=dict(ok=True)),
    )
    assert second.counts["member_003"]["complete_work"] == 1
    assert keep.counts["member_003"]["complete_work"] == 0
    return dict(
        task=IID,
        manifest=MANIFEST,
        step=62,
        remaining_per_arm=remaining,
        inherited_per_arm=old.TEAM - remaining,
        model_calls=0,
        original_counts=before["counts"],
        actions_replayed=list(steps),
        isolated_observers=True,
        second_restore=True,
    )


def worker(arm):
    old.bind(
        old.pilot.branch,
        GEN=GEN,
        V=V,
        freeze=lambda: old.read(old.PLAN),
        row_for=old.task,
        eligible_opening=old.packet,
        make_observer=old.observer,
        resumed_observer=old.resume,
    )(
        IID,
        arm,
        workflow_module=old.workflow,
        dynamic_override=True,
        experience=False,
        pair_source="O-Full",
        replay_selected=True,
        parent_generation=old.GEN,
    )


def main():
    command, *args = sys.argv[1:]
    if command in ("control", "go") and not args:
        proof = control()
        old.save(DEST / "restore-control.json", proof)
        if command == "go":
            GEN.mkdir(parents=True, exist_ok=True)
            with (GEN / "queue.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                reserve = 2 * 8000 * proof["remaining_per_arm"]
                outcome = old.bind(old.block, GEN=GEN, call=call)(
                    IID, old.PAIRS, "pair-blocks", reserve, dict(manifest=MANIFEST)
                )
                old.save(DEST / "queue.json", outcome)
        return
    iid, arm = args
    if iid != IID or arm.removesuffix("-delivery") not in old.PAIRS:
        raise ValueError(args)
    if command == "official":
        from score_verified25 import score

        target = GEN.parents[1] / "scores" / V / arm / iid / "score.json"
        if not target.exists():
            score(iid, arm, V, V, frozen_panel=old.PLAN)
    elif arm in old.PAIRS and command == "worker":
        worker(arm)
    elif arm in old.PAIRS and command == "score":
        old.bind(old.pilot.score, GEN=GEN, V=V, row_for=old.task, invoke=call)(iid, arm)
    else:
        raise ValueError(args)


if __name__ == "__main__":
    main()
