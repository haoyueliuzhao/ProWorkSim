"""Restore the organization contract for the two prescribed v314 controls only."""

import fcntl
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resume_windows_v314 as resumed
from proworksim.software_osa_events_v264 import Observer as ContractObserver

base = resumed.base
old = base.old
controls = {kind + "-r2": task for kind, task in base.CONTROLS.items()}


def observer(trail, pk, seed, arm, team, cp):
    context = SimpleNamespace(**vars(base.ctx), exit_risks=base.ctx.previous.exit_risks)
    activate = old.bind(base.activate_control, ctx=context)
    factory = old.bind(base.observer, activate_control=activate)
    parent = factory(trail, pk, seed, arm.removesuffix("-r2"), team, cp)

    class ControlObserver(parent):
        def attach(self, w, rt, task, out, signals, public):
            super().attach(w, rt, task, out, signals, public)
            # The four worker-only arms need no organization controller. Only
            # the prescribed controls must bind it before resume applies a patch.
            self.contract = ContractObserver(self.checkpoint, "coverage", "O2")
            self.contract.attach(w, rt, task, out, signals, public)

    return ControlObserver


def main():
    plan = old.read(base.PLAN)
    if plan != base.protocol() or old.read(resumed.REVISION) != resumed.contract():
        raise ValueError("Control protocol or checkpoint drift")
    if sys.argv[1:] == ["go"]:
        with (base.CASH.parent / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            dispatch = old.bind(base.dispatch, __file__=__file__)
            old.bind(base.queue, dispatch=dispatch)([(i, a) for a, i in controls.items()])
        return
    cmd, task, arm = sys.argv[1:]
    if cmd != "worker" or controls.get(arm) != task:
        raise ValueError("Unregistered control")
    root = base.GEN / arm.removesuffix("-r2") / task
    original = old.read(root / "generation-status.json")
    if (
        original["status"] != "technical_unknown"
        or original["actual_usage"] != {}
        or "contract_observer" not in original["error"]
        or (root / "episode/control.json").exists()
    ):
        raise ValueError("Only recover a zero-call failure before activation")
    prior = base.GEN / (arm.removesuffix("-r2") + "-r1") / task
    result = old.read(prior / "generation-status.json")
    if (
        result["status"] != "technical_unknown"
        or result["actual_usage"] != {}
        or "exit_risks" not in result["error"]
        or (prior / "episode/control.json").exists()
    ):
        raise ValueError("Prior control attempt not eligible")
    ctx = SimpleNamespace(**{**vars(base.ctx), "workflow": resumed.workflow})
    old.bind(base.run, observer=observer, CONTROLS=controls, ctx=ctx)(task, arm, plan)


if __name__ == "__main__":
    main()
