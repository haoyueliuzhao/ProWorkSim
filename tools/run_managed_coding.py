"""Run a new OSA-managed coding task with the current interface on an admitted project meter."""

from pathlib import Path
from types import SimpleNamespace

import run_dynamic_panel_v248_2 as runtime
from proworksim import software_assignment_contract as workflow
from proworksim import software_assignment_policy as policy
from proworksim import software_evidence_v262 as archived_workflow
from proworksim import software_osa_decision_v264 as archived_policy
from proworksim.software_osa_events_v264 import Observer
from proworksim.software_fixed_organization_clone_v131 import clone_function


class Actor(runtime.Actor):
    @staticmethod
    def public_unittest_observer(base):
        cases = Path(__file__).with_name("public_test_django_cases.py").read_bytes()
        return base + b"\n" + cases + b"\ndef _install_unittest():\n    install_django_cases(begin, finish, abandon)\n"


def generate(
    task,
    output,
    meter,
    *,
    checkpoint=None,
    dynamic=True,
    mode="O2",
    observer_type=Observer,
    opening=None,
    archived_profile=False,
):
    """The caller owns the task list, restart identity and cash admission. No global defaults are changed."""
    if mode not in {"K", "O1", "O2"}:
        raise ValueError("Unknown strategy condition")
    execution, decisions = (
        (archived_workflow, archived_policy) if archived_profile else (workflow, policy)
    )
    if archived_profile and opening is not None:
        raise ValueError("The archived dynamic policy did not generate an initial organization")
    first = runtime.first
    worker_limit = first.LIMIT
    planning_tokens = 0
    if opening is not None:
        from proworksim.software_opening_planner import planning_debit

        planning_tokens = planning_debit(opening)
        worker_limit -= planning_tokens
        if worker_limit <= 0:
            raise ValueError("The opening exhausted the shared team token allowance")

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
            "Actor": runtime.Actor if archived_profile else Actor,
            "substrate": SimpleNamespace(
                **{**vars(first.M.substrate), "prepare_case": runtime.prepare_case}
            ),
        }
    )
    run = clone_function(
        first.generate,
        {
            **vars(first),
            "LIMIT": worker_limit,
            "M": module,
            "restore_world": restore,
            "install": execution.install,
            "patch": decisions,
            "Execution": execution.Execution,
            "slot": lambda index, arm: meter.slot,
        },
    )
    if opening is not None:
        if checkpoint:
            raise ValueError("An opening belongs to the original task before any worker action")
        from proworksim.software_opening_planner import opening_observer

        observer_type = opening_observer(observer_type, opening)
    observer = observer_type(Path(checkpoint) if checkpoint else None, "coverage", mode)
    result = run(
        dict(index=task["index"], initial=2),
        "K" if mode == "K" else "O-DYNAMIC" if dynamic else "O-FIXED",
        Path(output),
        fresh_task=task,
        shared_meter=meter,
        paired=observer,
    )
    world = getattr(observer, "w", None)
    if world is not None and hasattr(world, "assignment_ledger"):
        from proworksim.storage import atomic_write, json_bytes

        target = Path(output) / "assignment-ledger.json"
        try:
            ledger = world.assignment_ledger()
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            ledger = {
                "status": "audit_export_incomplete",
                "error": str(exc),
                "source": "prepared/world/control/state.json",
            }
        atomic_write(target, json_bytes(ledger))
    if opening is not None:
        from proworksim.storage import atomic_write, json_bytes
        import json

        path = Path(output) / "result.json"
        ending = json.loads(path.read_bytes())
        ending["planning_tokens"] = planning_tokens
        if type(ending.get("logical_tokens")) is int:
            ending["execution_tokens"] = ending["logical_tokens"]
            ending["logical_tokens"] += planning_tokens
        atomic_write(path, json_bytes(ending))
    return result
