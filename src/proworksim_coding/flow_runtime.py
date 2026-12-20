"""Single entry for S/K/O and same-checkpoint ablations. Caller owns the inference budget."""

from collections import defaultdict
from copy import deepcopy
import json

from .temporal import Timeline
from .graph_window import GraphWindow
from .continuation import resume


def restore(data):
    fields = deepcopy(data["timeline"])
    t = Timeline(fields.pop("task"))
    if not t.task.get("flow"):
        raise ValueError("Only production-flow checkpoints carry artifact provenance")
    t.registry.update(fields.pop("registry"))
    fields["products"] = {(m, v): x for m, v, x in fields["products"]}
    for key in ("suspended", "closed"):
        fields[key] = set(fields[key])
    for key in ("checks", "cost"):
        fields[key] = defaultdict(list, fields[key])
    vars(t).update(fields)
    states = data["states"]
    for m in t.package:
        if states[m]["candidate"]["tree"] != t.current[m]:
            raise ValueError("checkpoint version mismatch")
    return t, states, [item for items in data["inbox"].values() for item in items]


def execute(task, arm, model, folder, *, boundary=None):
    if boundary is None:
        if arm not in {"S", "K", "O"}:
            raise ValueError("unknown arm")
        t = Timeline(dict(task, flow=True, verification=True, unified=True, arm=arm))
        coordinator = GraphWindow(arm, folder)
        states, mail, option = None, [], None
    else:
        if arm not in {"KEEP", "ADAPT"} or boundary["remaining"] != model.remaining:
            raise ValueError("invalid paired arm or budget")
        t, states, mail = restore(boundary)
        if t.task["instance_id"] != task["instance_id"] or task["base_tree"] != t.task["base_tree"]:
            raise ValueError("cross-task continuation")
        coordinator = GraphWindow("frozen", folder)
        coordinator.restored_windows = set(map(tuple, boundary["windows"]))
        coordinator.restored_notices = deepcopy(boundary["notices"])
        option = deepcopy(boundary["decision"]) if arm == "ADAPT" else None
        # Both branches start with the same prior focus, not a decision-specific one.
        coordinator.focal = {}
        if option:
            if not set(option["dims"]) - {"D7"}:
                raise ValueError("not a structural change")
            # Isolate D0-D6. No extra lead turn or selective context in just one arm.
            option.update(order=[], focus_events=[])
            option["dims"] = [d for d in option["dims"] if d != "D7"]
    try:
        result = resume(t, states, mail, model, folder, option, coordinator=coordinator)
    except Exception as exc:
        if folder.is_dir() and not isinstance(exc, FileExistsError):
            (folder / "interruption.json").write_text(
                json.dumps(dict(error=type(exc).__name__, tokens=model.used, events=len(t.events)))
            )
        raise
    (folder / "terminal.json").write_text(json.dumps(result))
    (folder / "organization.json").write_text(json.dumps(coordinator.final(t)))
    return result, t
