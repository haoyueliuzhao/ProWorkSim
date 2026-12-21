"""External transport and export for one unmodified offline OpenHands Agent."""

from contextlib import closing
import json

from .actor import Actor
from .team import store


def run_single(task, model, folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder / "patches").mkdir()
    model.audit_contract = True
    model.transport_profile = "native-openhands"
    public = {key: task[key] for key in ("issue", "actor_image", "actor_head", "base_tree")}
    with closing(Actor(dict(public, native_single=True), "A", False, folder, model.model)) as actor:
        run = actor.turn({"run_native": True}, model)
        final = actor.export()
    raw = store(folder, final)
    finished = run["status"] == "finished" and run["explicit_finish"]
    report = dict(
        finished=finished,
        termination=run["status"],
        explicit_finish=run["explicit_finish"],
        delivery_status="DELIVERED"
        if finished
        else "BUDGET_EXHAUSTED"
        if run["status"] == "budget"
        else "NOT_DELIVERED",
        tokens=model.used,
        digest=final["digest"],
        tree=final["tree"],
    )
    pred = dict(
        instance_id=task["instance_id"],
        model_name_or_path="OpenHands",
        model_patch=raw.decode("utf-8", "surrogateescape"),
    )
    for name, value in (("native", run), ("prediction", pred), ("terminal", report)):
        (folder / f"{name}.json").write_text(json.dumps(value))
    return report
