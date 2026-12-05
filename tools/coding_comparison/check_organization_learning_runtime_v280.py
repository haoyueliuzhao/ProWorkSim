"""Exercise predecision recording, resume and unchanged OSA visibility through the native SDK."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptation_runtime as native
import check_membership_v247 as fixture
import organization_learning_runtime_v280 as learning
from organization_learning_v280 import ART, save, read
from run_dynamic_panel_v248 import Signals


def check(world, runtime, folder):
    trail = native.Trail(folder)
    gen, observer_type = learning.generation(trail, native.managed.Observer)
    obs = observer_type(None, "coverage", "O2")
    req = [dict(id=k, exact_public_quote=k) for k in world.dynamic()["work"]["work_root"]["scope"]]
    obs.attach(
        world,
        runtime,
        dict(instance_id="sdk", requirements=req),
        folder,
        Signals(),
        dict(instance_id="sdk", problem_statement="Inspect the public task."),
    )
    runtime.select_next()
    outcome = runtime.step()
    obs.observe(outcome, {})
    facts = {}
    public = gen.__globals__["policy"].public_state(world, runtime, facts, "O2")
    rows = list((folder / "decision-evidence").glob("*.json"))
    if len(rows) != 1 or not outcome["response"]["ok"]:
        raise ValueError("Expected a native observation and a frozen pre-decision state")
    recorded = read(rows[0])
    reference = native.managed.policy.public_state(world, runtime, facts, "O2")
    if (
        reference != public
        or "members" not in recorded
        or not recorded["members"][outcome["worker_id"]]["actions"]
    ):
        raise ValueError("Missing actual action or changed policy input")
    restored = learning.DecisionHistory(folder)
    restored.observe(outcome, runtime.opportunities)
    same = restored.freeze(public, runtime.opportunities)
    if recorded != same or len(restored.events) != 1:
        raise ValueError("Recovered predecision state does not match")
    return dict(
        passed=True,
        provider_requests=0,
        native_action=outcome["decision"]["action"],
        opportunity=runtime.opportunities,
        captured_before_osa=True,
        identical_policy_input=True,
        resume_same_frame=True,
        frame=recorded,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        result = native.clone_function(
            fixture.exercise, {**vars(fixture), "install": native.managed.workflow.install}
        )(
            Path(tmp),
            graph_control=check,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=native.managed.workflow.Execution,
        )
    save(ART / "live-sdk.json", result)
