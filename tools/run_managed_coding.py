"""Run a new OSA-managed coding task with the current interface on an admitted project meter."""

from pathlib import Path
from types import SimpleNamespace

import run_dynamic_panel_v248_2 as runtime
from proworksim import software_coding_workflow as workflow
from proworksim.software_fixed_organization_clone_v131 import clone_function


class Observer(workflow.Observer):
    def resume(self, facts):
        for member in self.rt.members:
            self.rt.policies[member].conversation.send_message(
                "Continue the original public issue. Use dynamic_status to inspect your current work, the organization or delivery."
            )
        return facts


def generate(task, output, meter, *, checkpoint=None, dynamic=True):
    """The caller owns the task list, restart identity and cash admission. No global defaults are changed."""
    first = runtime.first

    def restore(prepared, path):
        result = first.restore_world(prepared, path)
        w = prepared.world
        with w.store.lock():
            w.state = w.store.load()
            w._software().setdefault(
                "membership_v247", dict(roles={}, paused=[], priority=[], receipts={}, version=0)
            )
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
            "patch": workflow,
            "Execution": workflow.Execution,
            "slot": lambda index, arm: meter.slot,
        },
    )
    observer = Observer(Path(checkpoint) if checkpoint else None, "coverage", 5)
    return run(
        dict(index=task["index"], initial=2),
        "O-DYNAMIC" if dynamic else "O-FIXED",
        Path(output),
        fresh_task=task,
        shared_meter=meter,
        paired=observer,
    )
