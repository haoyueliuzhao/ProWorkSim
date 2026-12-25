"""Single entry for S/K/O and same-checkpoint ablations. Caller owns the inference budget."""

from collections import defaultdict
from copy import deepcopy
import json

from .temporal import Timeline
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
    if task.get("four_views"):
        if task.get("pool"):
            from .pool import Pool as Controller
        else:
            from .delegation import Controller
    else:
        from .graph_window import GraphWindow
    if task.get("contract_v354"):
        if not task.get("reliable"):
            raise ValueError("v354 requires reliable mode")
        model.audit_contract = True
    if boundary is None:
        if task.get("contract_v354") and arm == "O":
            task = dict(task, adaptive=True)
        if arm not in {"S", "K", "O"}:
            raise ValueError("unknown arm")
        t = Timeline(dict(task, flow=True, verification=True, unified=True, arm=arm))
        coordinator = Controller() if task.get("four_views") else GraphWindow(arm, folder)
        states, mail, option = None, [], None
    elif task.get("four_views"):
        t, states, mail = restore(boundary)
        if (
            boundary["remaining"] != model.remaining
            or boundary.get("decision") is not None
            or t.task
            != dict(
                task, run_id=t.task["run_id"], flow=True, verification=True, unified=True, arm=arm
            )
            or t.plan["integrator"] != "A"
            or getattr(t, "delivery", {}).get("state") in ("BUDGET_EXHAUSTED", "DELIVERED")
        ):
            raise ValueError("different task, protocol, live checkpoint or budget required")
        from .records import validate_restore

        validate_restore(t)
        parent_run = t.task["run_id"]
        t.task["run_id"] = task["run_id"]
        t.emit("restored_from", "controller", parent_run, prior_events=len(t.events))
        coordinator = Controller()
        coordinator.restored_windows = set(map(tuple, boundary["windows"]))
        coordinator.restored_notices = deepcopy(boundary["notices"])
        t.archived = 0
        option = None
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
        if bool(task.get("contract_v354")) != bool(t.task.get("contract_v354")):
            raise ValueError("different opening and continuation contracts")
        if t.task.get("contract_v354"):
            from .decision_contract import VERSION

            if t.task.get("contract_version") != VERSION:
                raise ValueError("stale opening contract")
            if not factor:
                raise ValueError("v354 requires an explicit factorial arm")
            from .decision_contract import SELECTION

            selection = task.get("selection", "S3")
            if selection not in SELECTION or (selection != "S3" and not FACTORS[factor][1]):
                raise ValueError("unsupported selection intervention")
            t.task["selection"] = selection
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
        if t.task.get("pool"):
            from .pool import Paused
            if isinstance(exc,Paused):
                raise
        if folder.is_dir() and not isinstance(exc, FileExistsError):
            if t.task.get("reliable") and t.plan:
                from .reliability import lifecycle

                from .coordination_evidence import classify_failure

                if getattr(t, "delivery", {}).get("state") in {"BUDGET_EXHAUSTED", "DELIVERED"}:
                    t.emit(
                        "archive_failed",
                        "controller",
                        status="incomplete",
                        error=type(exc).__name__,
                    )
                else:
                    lifecycle(
                        t, "INTERRUPTED", error=type(exc).__name__, failure=classify_failure(exc)
                    )
                (folder / "timeline.json").write_text(json.dumps(t.events))
            (folder / "interruption.json").write_text(
                json.dumps(dict(error=type(exc).__name__, tokens=model.used, events=len(t.events)))
            )
        raise
    (folder / "terminal.json").write_text(json.dumps(result))
    snapshot = coordinator.final(t)
    (folder / "organization.json").write_text(json.dumps(snapshot))
    if t.task.get("four_views"):
        from .experience import traces

        rows = traces(
            t.task["run_id"], t.task["instance_id"], t.events, result, snapshot["registry"]
        )
        (folder / "decisions.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    if t.task.get("evidence_arm") or t.task.get("four_views"):
        from .independence import journal

        journal(folder, t)
        (folder / "timeline.json").write_text(json.dumps(t.events))
    return result, t


def opening(task, model, folder):
    """Build exactly once. Snapshot all real SDK conversations before the first worker action."""
    from .actor import Actor
    from .graph_window import initialize
    from .organization import checkpoint
    from contextlib import ExitStack
    from time import time

    if task.get("contract_v354"):
        if not task.get("reliable"):
            raise ValueError("v354 requires reliable mode")
        model.audit_contract = True
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    t = Timeline(dict(task, adaptive=True, flow=True, verification=True, unified=True, arm="O"))
    if task.get("contract_v354"):
        from .decision_contract import VERSION

        t.task["contract_version"] = VERSION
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
