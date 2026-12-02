"""Run a new OSA-managed coding task with the current interface on an admitted project meter."""

from pathlib import Path
from types import SimpleNamespace

import run_dynamic_panel_v248_2 as runtime
from proworksim import software_evidence_v262 as workflow
from proworksim import software_osa_decision_v264 as policy
from proworksim.software_osa_events_v264 import Observer
from proworksim.software_fixed_organization_clone_v131 import clone_function


def generate(
    task, output, meter, *, checkpoint=None, dynamic=True, mode="O2", observer_type=Observer
):
    """The caller owns the task list, restart identity and cash admission. No global defaults are changed."""
    if mode not in {"K", "O1", "O2"}:
        raise ValueError("Unknown strategy condition")
    first = runtime.first

    def restore(prepared, path):
        result = first.restore_world(prepared, path)
        w = prepared.world
        with w.store.lock():
            w.state = w.store.load()
            w._software().setdefault(
                "membership_v247", dict(roles={}, paused=[], priority=[], receipts={}, version=0)
            )
            w._software()["case"]["member_limits"].update(
                births_enabled=True, max_live_members=3, max_cumulative_births=3
            )
            w.restore_evidence()
            w.store.save(w.state)
        return result

    module = SimpleNamespace(
        **{
            **vars(first.M),
            "Actor": runtime.Actor,
            "substrate": SimpleNamespace(
                **{**vars(first.M.substrate), "prepare_case": runtime.prepare_case}
            ),
        }
    )
    run = clone_function(
        first.generate,
        {
            **vars(first),
            "M": module,
            "restore_world": restore,
            "install": workflow.install,
            "patch": policy,
            "Execution": workflow.Execution,
            "slot": lambda index, arm: meter.slot,
        },
    )
    observer = observer_type(Path(checkpoint) if checkpoint else None, "coverage", mode)
    return run(
        dict(index=task["index"], initial=2),
        "K" if mode == "K" else "O-DYNAMIC" if dynamic else "O-FIXED",
        Path(output),
        fresh_task=task,
        shared_meter=meter,
        paired=observer,
    )
