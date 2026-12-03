"""Run a new OSA-managed coding task with the current interface on an admitted project meter."""

from pathlib import Path
from types import SimpleNamespace
import time

import run_dynamic_panel_v248_2 as runtime
from proworksim import software_assignment_contract as workflow
from proworksim import software_assignment_policy as policy
from proworksim import software_evidence_v262 as archived_workflow
from proworksim import software_osa_decision_v264 as archived_policy
from proworksim.software_osa_events_v264 import Observer
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim import software_public_regressions as regressions
from proworksim.storage import atomic_write, json_bytes, read_json


class Actor(runtime.Actor):
    @staticmethod
    def public_unittest_observer(base):
        cases = Path(__file__).with_name("public_test_django_cases.py").read_bytes()
        return (
            base
            + b"\n"
            + cases
            + b"\ndef _install_unittest():\n    install_django_cases(begin, finish, abandon)\n"
        )


class ComparedActor(Actor):
    """Measure a failing worker-selected command on the unmodified public tree in an isolated actor."""

    def test(self, *, files, entry_metadata, request):
        reply = super().test(files=files, entry_metadata=entry_metadata, request=request)
        ex = reply["execution"]
        if (
            not ex.get("command_executed")
            or ex.get("timed_out")
            or ex.get("hidden_evaluator")
            or ex["input_tree_sha256"] != request["tree_sha256"]
        ):
            return reply
        baseline_tree = self.baseline["tree"]["tree_sha256"]
        selector = ex["public_test_selection"]
        observer = (ex.get("test_evidence") or {}).get("observer_sha256")
        fingerprint = regressions.key(
            [self.row["image_name"], baseline_tree, observer, selector, ex["argv"]]
        )
        folder = self.folder / "baseline-comparisons" / fingerprint
        cache = folder / "observations.json"
        original = ex["input_tree_sha256"] == baseline_tree
        if not original and reply["passed"]:
            return reply
        facts = regressions.case_facts(reply, files)
        reference = dict(
            candidate_tree=ex["input_tree_sha256"],
            baseline_tree=baseline_tree,
            selection=selector,
            comparison_id=fingerprint,
        )
        if original:
            if facts[0] and not cache.exists():
                folder.mkdir(parents=True, exist_ok=True)
                atomic_write(
                    cache,
                    json_bytes(
                        dict(
                            nodes=facts[0],
                            errors=facts[1],
                            stdout=ex["stdout_sha256"],
                            source="worker_test_on_original_tree",
                        )
                    ),
                )
            return reply
        failing_paths = {
            n.partition("::")[0] for n, s in facts[0].items() if s in {"failed", "error"}
        }
        if not any(
            p in self.baseline["files"] and files.get(p) == self.baseline["files"][p]
            for p in failing_paths
        ):
            reply["baseline_comparison"] = {**reference, "status": "no_unchanged_named_test"}
            return reply
        if not cache.exists():
            root = folder.parent
            # Controls share the task deadline and run serially; repeated selections reuse their original journal.
            if (
                (folder / "attempt.json").exists()
                or len(list(root.glob("*/attempt.json"))) >= 4
                or time.monotonic() + 30 >= request["hard_deadline_monotonic"]
            ):
                reply["baseline_comparison"] = {**reference, "status": "reference_unavailable"}
                return reply
            folder.mkdir(parents=True, exist_ok=True)
            atomic_write(folder / "attempt.json", json_bytes(reference))
            other = Actor(self.row, folder / "actor")
            try:
                other.start()
                other.bind_deadline(
                    SimpleNamespace(hard_at=min(request["hard_deadline_monotonic"], other.hard_at))
                )
                other.world = SimpleNamespace(
                    scheduled_member=request["actor_id"],
                    live_members=lambda: (request["actor_id"],),
                )
                test = {
                    **request,
                    "call_index": 1,
                    "tree_sha256": baseline_tree,
                    "source_reference": {
                        "object_id": "original-repository",
                        "version_id": "baseline",
                    },
                    "hard_deadline_monotonic": other.task_deadline,
                }
                raw = other.test(
                    files=other.baseline["files"],
                    entry_metadata=other.baseline["entry_metadata"],
                    request=test,
                )
                control = raw["execution"]
                if (
                    other.baseline["tree"]["tree_sha256"] != baseline_tree
                    or control["input_tree_sha256"] != baseline_tree
                    or control.get("hidden_evaluator")
                    or not control.get("command_executed")
                    or control.get("timed_out")
                    or control["argv"] != ex["argv"]
                    or control.get("public_test_selection") != selector
                    or (control.get("test_evidence") or {}).get("observer_sha256") != observer
                ):
                    raise ValueError("Reference execution differs from the selected public command")
                nodes, errors = regressions.case_facts(raw, other.baseline["files"])
                if not nodes:
                    raise ValueError("Reference run has no complete named cases")
                atomic_write(
                    cache,
                    json_bytes(
                        dict(
                            nodes=nodes,
                            errors=errors,
                            stdout=control["stdout_sha256"],
                            source="isolated_original_tree",
                        )
                    ),
                )
            except Exception as exc:
                # A failed reference is inconclusive. The actual worker test still has a valid receipt.
                atomic_write(
                    folder / "reference-error.json",
                    json_bytes(dict(error=type(exc).__name__, detail=str(exc)[:600])),
                )
            finally:
                other.close()
        if cache.exists():
            recorded = read_json(cache)
            reply["baseline_comparison"] = {
                **reference,
                "status": "compared",
                "baseline_stdout": recorded["stdout"],
                "source": recorded["source"],
                "failures": regressions.compare(recorded, facts, files, self.baseline["files"]),
            }
        else:
            reply["baseline_comparison"] = {**reference, "status": "reference_unavailable"}
        return reply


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
            "Actor": runtime.Actor if archived_profile else ComparedActor,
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
