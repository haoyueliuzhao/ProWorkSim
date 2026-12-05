"""Zero-provider SDK control; these actions are not part of the native research sample."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_organization_learning_runtime_v280 as previous
from record_prospective_organization_v286 import WindowRecorder
from prepare_native_external_anomalies_v286 import OUT
from organization_learning_v280 import read, save


def exercise(world, rt, folder):
    logger = WindowRecorder(folder / "windows")
    n = previous.native
    gen, cls = previous.learning.generation(
        n.Trail(folder), n.managed.Observer, window_recorder=logger
    )
    ob = cls(None, "coverage", "O2")
    req = [dict(id=k, exact_public_quote=k) for k in world.dynamic()["work"]["work_root"]["scope"]]
    ob.attach(
        world,
        rt,
        dict(instance_id="sdk", requirements=req),
        folder,
        previous.Signals(),
        dict(instance_id="sdk", problem_statement="Inspect the public task."),
    )
    for _ in range(8):
        rt.select_next()
        out = rt.step()
        ob.observe(out, {})
    public = gen.__globals__["policy"].public_state(world, rt, {}, "O2")
    if public != n.managed.policy.public_state(world, rt, {}, "O2"):
        raise ValueError("Changed live OSA input")
    (window,) = map(read, logger.root.glob("window-*.json"))
    (dec,) = map(read, logger.root.glob("decision-*.json"))
    if window["modes"] != ["fixed"] or len(window["events"]) != 8 or dec["organization_activated"]:
        raise ValueError("Unbound passive observation")
    return dict(
        passed=True,
        source="scripted native SDK fixture",
        opportunities=8,
        original_receipts=[r["origin"]["receipt_sha256"] for r in window["events"]],
        graph_objects=dec["refs"],
        new_research_windows=0,
        model_calls=0,
    )


if __name__ == "__main__":
    n = previous.native
    fixture = previous.fixture
    with TemporaryDirectory() as tmp:
        rec = n.clone_function(
            fixture.exercise, {**vars(fixture), "install": n.managed.workflow.install}
        )(
            Path(tmp),
            graph_control=exercise,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=n.managed.workflow.Execution,
        )
    save(OUT / "native-sdk-control.json", rec)
