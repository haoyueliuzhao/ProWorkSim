"""Check the new prompt on actual task packets and the existing executable graph contract."""

from pathlib import Path
import sys, json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_autonomous_v305 as run
from check_opening_experience_v296 import example, controls

old = run.old
p = old.read(run.PLAN)
assert p["prompts"] == dict(opening=run.OPEN, midtask=run.MID, worker=run.WORKER)
pk = old.read(run.DEST / "inputs" / (p["pilot"][0] + ".json"))
decide = old.bind(run.pilot.former.choice.opening_decision, OPEN=run.OPEN)
good = example(pk)
good = {k: v for k, v in good.items() if k not in ("reason", "simpler_alternative")}


def ask(wire, phase):
    assert wire["messages"][0]["content"] == run.OPEN
    assert json.loads(wire["messages"][-1]["content"])["organization_experience"] == []
    return dict(
        choices=[
            dict(
                message=dict(
                    tool_calls=[
                        dict(function=dict(name="submit_initial_graph", arguments=json.dumps(good)))
                    ]
                )
            )
        ]
    )


assert decide(pk, [], ask)["status"] == "model_valid"
invalid = controls(pk)
for r in p["rows"]:
    source = old.read(run.DEST / "inputs" / (r["instance_id"] + ".json"))
    assert r["input_sha256"] == old.identity(source)
    run.pilot.opening.compile_plan(source, run.pilot.opening.fixed(source))
previous = old.GEN.with_name("osa-matched-experience-v304")
checkpoints = {
    m: len(list((previous / m / "fb-16bb4920f9315250/episode").glob("**/checkpoint/manifest.json")))
    for m in ("O0", "OE")
}
old.save(
    run.DEST / "admission.json",
    dict(
        model_calls=0,
        checked_inputs=len(p["rows"]),
        opening_valid=True,
        rejected_invalid_graphs=invalid,
        previous_meson_checkpoint_manifests=checkpoints,
        inherited_sdk_controls=[
            "artifacts/osa-verification-duty-v303/single-sdk.json",
            "artifacts/osa-restored-pair-v302/common-workflow-control.json",
            "artifacts/osa-contract-v262/reversible-patch-controls.json",
            "artifacts/osa-task-evolution-v294/routing-and-membership-controls.json",
        ],
    ),
)
