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
        from .reliability import FACTORS

        factor = arm if arm in FACTORS else None
        if factor:
            arm = "I" if factor == "G00" else "D"
        if (
            arm not in {"KEEP", "ADAPT", "I", "D", "D7", "FULL"}
            or boundary["remaining"] != model.remaining
        ):
            raise ValueError("invalid paired arm or budget")
        t, states, mail = restore(boundary)
        if factor:
            if not t.task.get("reliable"):
                raise ValueError("missing reliability gate")
            t.task["factor"] = factor
        if t.task["instance_id"] != task["instance_id"] or task["base_tree"] != t.task["base_tree"]:
            raise ValueError("cross-task continuation")
        shared = arm in ("I", "D")
        if shared != (boundary["decision"] is None) or (
            shared and (t.last_action or not t.task.get("adaptive"))
        ):
            raise ValueError("wrong fork stage")
        coordinator = GraphWindow("O" if arm == "D" else "frozen", folder)
        coordinator.restored_windows = set(map(tuple, boundary["windows"]))
        coordinator.restored_notices = deepcopy(boundary["notices"])
        option = deepcopy(boundary["decision"]) if arm in {"ADAPT", "D7", "FULL"} else None
        coordinator.focal = deepcopy(boundary["focus"]) if shared else {}
        if option:
            if not set(option["dims"]) - {"D7"}:
                raise ValueError("not a structural change")
            if arm == "ADAPT":
                option.update(order=[], focus_events=[])
                option["dims"] = [d for d in option["dims"] if d != "D7"]
            if arm == "D7":
                if not set(option["order"]) <= set(t.package):
                    raise ValueError("D7 recipient unavailable in original team")
                option.update(
                    action="KEEP",
                    plan=deepcopy(t.plan),
                    dims=["D7"] if "D7" in option["dims"] else [],
                )
    try:
        result = resume(t, states, mail, model, folder, option, coordinator=coordinator)
    except Exception as exc:
        if folder.is_dir() and not isinstance(exc, FileExistsError):
            if t.task.get("reliable") and t.plan:
                from .reliability import lifecycle

                lifecycle(t, "INTERRUPTED", error=type(exc).__name__)
                (folder / "timeline.json").write_text(json.dumps(t.events))
            (folder / "interruption.json").write_text(
                json.dumps(dict(error=type(exc).__name__, tokens=model.used, events=len(t.events)))
            )
        raise
    (folder / "terminal.json").write_text(json.dumps(result))
    (folder / "organization.json").write_text(json.dumps(coordinator.final(t)))
    return result, t


def opening(task, model, folder):
    """Build exactly once. Snapshot all real SDK conversations before the first worker action."""
    from .actor import Actor
    from .graph_window import initialize
    from .organization import checkpoint
    from contextlib import ExitStack
    from time import time

    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    t = Timeline(dict(task, adaptive=True, flow=True, verification=True, unified=True, arm="O"))
    t.clock = time()
    initialize(t, model, "O")
    with ExitStack() as cleanup:
        actors = {}
        for m in t.package:
            a = Actor(t.task, m, True, folder, model.model)
            cleanup.callback(a.close)
            a.send(dict(save_point=True, prime_issue=True))
            state = a.read(120)["state"]
            if not state["events"] or state["candidate"]["tree"] != task["base_tree"]:
                raise RuntimeError("unprimed opening")
            actors[m] = a
        checkpoint(t, actors, {}, {}, set(), model, None, folder, [], {})
    data = json.loads((folder / "boundary.json").read_bytes())
    restore(data)
    return data
