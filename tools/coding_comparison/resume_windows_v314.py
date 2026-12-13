"""All four arms share a window label. Do not modify a captured prefix or its accounting."""

import json, sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_windows_v314 as base
from run_windows_v314 import old, GEN, DEST, PLAN, ctx, TASKS, TEAM

LABEL = (
    "The platform ceiling is not this experiment's allowance. "
    f"This worker window allows {TEAM} total team input and output tokens including the shared prefix. "
    "The current available amount excludes holds for later opportunities. No further turn is guaranteed."
)
REVISION = DEST / "continuation.json"


def workflow(strategy, spec, arm):
    stack = ctx.workflow(strategy, spec, arm)

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            messages = shown["messages"]
            messages[0]["content"] += "\n" + LABEL
            card = json.loads(messages[-1]["content"])
            allocation = getattr(rt, "active_delivery_allocation", None) or {}
            card["decision_context"].update(
                window_limit=TEAM, held_for_later=allocation.get("held_for_later", 0)
            )
            messages[-1]["content"] = ctx.compact(card)
            meta["shown_wire"] = ctx.identity(shown)
        return shown, meta

    class Execution(stack.Execution):
        __init__ = old.bind(stack.Execution.__init__, worker_view=view)

    return SimpleNamespace(**{**vars(stack), "Execution": Execution, "view": view})


def contract():
    points = {}
    for task in TASKS:
        ep = GEN / base.PREFIX / task / "episode"
        boundary = ep / "boundary-v314.json"
        status = ep.parent / "generation-status.json"
        if not status.exists():
            raise RuntimeError("Wait for prefix queue closure")
        s = old.read(status)
        if s["status"] != "captured":
            continue
        b = old.read(boundary)
        if b["tokens"] != s["actual_usage"]["settled"]["tokens"] or b["step"] != 4:
            raise RuntimeError("Prefix charge or step mismatch")
        points[task] = dict(
            manifest=b["checkpoint"], boundary=old.digest(boundary), tokens=b["tokens"]
        )
    return dict(
        original=old.digest(PLAN),
        continuation=old.digest(Path(__file__)),
        budget_label=LABEL,
        checkpoints=points,
    )


def main():
    if sys.argv[1] == "freeze":
        if old.read(PLAN) != base.protocol():
            raise RuntimeError("Source drift")
        old.freeze_file(REVISION, contract())
        return
    agreement = old.read(REVISION)
    if contract() != agreement:
        raise RuntimeError("Unbound continuation")
    if sys.argv[1] == "worker":
        task, arm = sys.argv[2:]
        if task not in agreement["checkpoints"] or arm == base.PREFIX:
            raise ValueError("Unregistered branch")
    elif sys.argv[1:] != ["branches"]:
        raise ValueError("Branches only")
    run = old.bind(base.run, ctx=SimpleNamespace(**{**vars(ctx), "workflow": workflow}))
    dispatch = old.bind(base.dispatch, __file__=__file__)
    queue = old.bind(base.queue, dispatch=dispatch)
    old.bind(base.main, run=run, queue=queue, TASKS=list(agreement["checkpoints"]))()


if __name__ == "__main__":
    main()
