"""Run a new OSA-managed coding task with the current interface on an admitted project meter."""

from pathlib import Path
import fcntl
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
from proworksim import software_repair_verification as repair
from proworksim.storage import atomic_write, json_bytes, read_json


class Actor(runtime.Actor):
    def __init__(self, row, folder, *, resume_test_calls=0):
        self.repair_goal = repair.objective(row)
        super().__init__(row, folder, resume_test_calls=resume_test_calls)
        if self.repair_goal:
            original = self.public_unittest_observer
            probe = Path(__file__).with_name("public_test_repair_inputs.py").read_bytes()
            setting = repr(self.repair_goal).encode("utf-8")
            self.public_unittest_observer = lambda base: (
                original(base) + b"\n_PWS_REPAIR_OBJECTIVE = " + setting + b"\n" + probe
            )

    @staticmethod
    def public_unittest_observer(base):
        cases = Path(__file__).with_name("public_test_django_cases.py").read_bytes()
        sympy = Path(__file__).with_name("public_test_sympy_cases.py").read_bytes()
        return (
            base
            + b"\n"
            + cases
            + b"\ndef _install_unittest():\n    install_django_cases(begin, finish, abandon)\n"
            + sympy
            + b"\n_original_sympy_installer = _install_sympy\ndef _install_sympy(module):\n"
            + b"    install_sympy_cases(module, begin, finish, abandon, _original_sympy_installer)\n"
        )


class ComparedActor(Actor):
    """Compare public failures and changed test modules on isolated original product code."""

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
        base_files = self.baseline["files"]
        base_meta = self.baseline["entry_metadata"]
        facts = regressions.case_facts(reply, files)
        paths = {node.partition("::")[0] for node in facts[0]}
        changed = sorted(
            p
            for p in paths
            if p in files
            and (files[p] != base_files.get(p) or entry_metadata[p] != base_meta.get(p))
        )
        reference = dict(
            candidate_tree=ex["input_tree_sha256"],
            baseline_tree=self.baseline["tree"]["tree_sha256"],
            selection=ex["public_test_selection"],
            changed_test_files=changed,
        )
        pristine = ex["input_tree_sha256"] == reference["baseline_tree"]
        failures = {node for node, status in facts[0].items() if status in {"failed", "error"}}
        folder, key = self._comparison_folder(ex, {})
        reference["comparison_id"] = key
        if not pristine and not failures and not changed and not self.repair_goal:
            if not reply["passed"]:
                reply["baseline_comparison"] = dict(reference, status="no_unchanged_named_test")
            return reply
        cached = folder / "observations.json"
        if pristine:
            if facts[0] and not cached.exists():
                folder.mkdir(parents=True, exist_ok=True)
                atomic_write(
                    cached,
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
        comparison = dict(reference, status="no_unchanged_named_test")
        if any(n.partition("::")[0] not in changed for n in failures):
            recorded = self._reference(folder, reference, ex, request, base_files, base_meta)
            if recorded:
                comparison.update(
                    status="compared",
                    baseline_stdout=recorded["stdout"],
                    source=recorded["source"],
                    failures=regressions.compare(recorded, facts, files, base_files),
                )
            else:
                comparison.update(status="reference_unavailable", reason=self._reference_status)
        # Copy only named Python test modules. Product files and repository configuration come
        # from the original checkout, including when the candidate also changed those files.
        test_paths = [
            p
            for p in (sorted(paths) if self.repair_goal else changed)
            if p in files
            and regressions.is_test_module(p)
            and entry_metadata[p].get("kind") == "file"
        ]
        if test_paths:
            from proworksim.repository_sources_v054 import tree_manifest

            overlay_files = {**base_files, **{p: files[p] for p in test_paths}}
            overlay_meta = {**base_meta, **{p: entry_metadata[p] for p in test_paths}}
            assets = None
            if self.repair_goal:
                try:
                    overlay_files, overlay_meta, assets = regressions.original_with_test_assets(
                        self.baseline, files, entry_metadata, test_paths
                    )
                except ValueError as error:
                    comparison["test_file_control"] = dict(
                        paths=test_paths, status="reference_unavailable", reason=str(error)
                    )
                    reply["baseline_comparison"] = comparison
                    return reply
            tree = tree_manifest(overlay_files, overlay_meta)["tree_sha256"]
            folder, key = self._comparison_folder(ex, {"test_overlay": tree})
            overlay = dict(reference, comparison_id=key, reference_tree=tree, test_files=test_paths)
            recorded = self._reference(folder, overlay, ex, request, overlay_files, overlay_meta)
            comparison["test_file_control"] = dict(
                reference_tree=tree,
                comparison_id=key,
                paths=test_paths,
                status="reference_unavailable" if recorded is None else "compared",
            )
            if assets is not None:
                comparison["test_file_control"]["test_assets"] = assets
            if not recorded:
                comparison["test_file_control"]["reason"] = self._reference_status
            if recorded:
                comparison["test_file_control"].update(
                    baseline_stdout=recorded["stdout"],
                    **regressions.test_contrast(facts, recorded, test_paths, files, base_files),
                )
                if self.repair_goal:
                    comparison["test_file_control"]["repair_verification"] = repair.compare(
                        self.repair_goal, recorded, reply, facts[0], files, base_files
                    )
        reply["baseline_comparison"] = comparison
        return reply

    def _comparison_folder(self, ex, overlay):
        parts = [
            self.row["image_name"],
            self.baseline["tree"]["tree_sha256"],
            (ex.get("test_evidence") or {}).get("observer_sha256"),
            ex["public_test_selection"],
            ex["argv"],
        ]
        if overlay:
            parts.append(overlay)
        fingerprint = regressions.key(parts)
        return self.folder / "baseline-comparisons" / fingerprint, fingerprint

    def _reference(self, folder, reference, ex, request, files, metadata):
        cache = folder / "observations.json"
        if cache.is_file():
            return read_json(cache)
        folder.parent.mkdir(parents=True, exist_ok=True)
        with (folder.parent / ".reference-budget.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if cache.is_file():
                return read_json(cache)
            if (folder / "attempt.json").exists():
                self._reference_status = "prior_attempt_without_complete_reference"
                return None
            available = self._reference_seconds(folder.parent)
            now = time.monotonic()
            deadline = min(request["hard_deadline_monotonic"], now + available)
            if deadline - now < 30:
                self._reference_status = (
                    "reference_time_budget" if available < 30 else "episode_deadline"
                )
                return None
            self._reference_status = "reference_execution_incomplete"
            try:
                return self._execute_reference(
                    folder, reference, ex, request, files, metadata, deadline
                )
            finally:
                atomic_write(
                    folder / "reference-time.json",
                    json_bytes({"wall_seconds": time.monotonic() - now}),
                )

    @staticmethod
    def _reference_seconds(parent):
        spent = 0.0
        for attempt in parent.glob("*/attempt.json"):
            timing = attempt.with_name("reference-time.json")
            if timing.exists():
                spent += read_json(timing)["wall_seconds"]
            else:
                # Charge crashed and legacy attempts conservatively when no measured duration exists.
                end = next(
                    (
                        p
                        for p in (
                            attempt.with_name("observations.json"),
                            attempt.with_name("reference-error.json"),
                        )
                        if p.exists()
                    ),
                    None,
                )
                spent += max(0, end.stat().st_mtime - attempt.stat().st_mtime) if end else 240.0
        return max(0.0, 240.0 - spent)

    def _execute_reference(self, folder, reference, ex, request, files, metadata, deadline):
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write(folder / "attempt.json", json_bytes(reference))
        other = Actor(self.row, folder / "actor")
        other.organization_id = getattr(self, "organization_id", "FREE2")
        other.dynamic_test_pool = self.dynamic_test_pool
        if hasattr(self, "public_test_pool"):
            other.public_test_pool = self.public_test_pool
        try:
            other.start()
            if other.baseline["tree"]["tree_sha256"] != reference["baseline_tree"]:
                raise ValueError("Reference repository differs from the worker baseline")
            other.bind_deadline(SimpleNamespace(hard_at=min(deadline, other.hard_at)))
            other.world = SimpleNamespace(
                scheduled_member=request["actor_id"], live_members=lambda: (request["actor_id"],)
            )
            tree = reference.get("reference_tree", reference["baseline_tree"])
            test = {
                **request,
                "call_index": 1,
                "tree_sha256": tree,
                "source_reference": {"object_id": "original-repository", "version_id": tree},
                "hard_deadline_monotonic": other.task_deadline,
            }
            raw = other.test(files=files, entry_metadata=metadata, request=test)
            control = raw["execution"]
            if (
                control["input_tree_sha256"] != tree
                or control.get("hidden_evaluator")
                or not control.get("command_executed")
                or control.get("timed_out")
                or control["argv"] != ex["argv"]
                or control.get("public_test_selection") != ex["public_test_selection"]
                or (control.get("test_evidence") or {}).get("observer_sha256")
                != (ex.get("test_evidence") or {}).get("observer_sha256")
            ):
                raise ValueError("Reference differs from the executed public command")
            nodes, errors = regressions.case_facts(raw, files)
            if not nodes:
                raise ValueError("Reference run has no complete named cases")
            result = dict(
                nodes=nodes,
                errors=errors,
                stdout=control["stdout_sha256"],
                source="original_code_with_candidate_tests"
                if "reference_tree" in reference
                else "isolated_original_tree",
            )
            if self.repair_goal:
                result["repair_inputs"] = repair.observed_inputs(raw)
            atomic_write(folder / "observations.json", json_bytes(result))
            return result
        except Exception as exc:
            atomic_write(
                folder / "reference-error.json",
                json_bytes(dict(error=type(exc).__name__, detail=str(exc)[:600])),
            )
            return None
        finally:
            other.close()


def with_test_pool(actor, execution):
    """Bind capacity per episode before launch, without changing the live roster."""
    pool = getattr(execution, "public_test_pool", None)
    if pool is None or getattr(execution, "organization_id", "FREE2") == "S1":
        return actor
    if not issubclass(actor, runtime.Actor):
        raise ValueError("Dynamic testers require the scheduled live member check")

    class ScopedActor(actor):
        public_test_pool = tuple(pool)

    return ScopedActor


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
    actor_type=None,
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

    selected_actor = actor_type or (runtime.Actor if archived_profile else ComparedActor)
    selected_actor = with_test_pool(selected_actor, execution)
    module = SimpleNamespace(
        **{
            **vars(first.M),
            "Actor": selected_actor,
            "public_context": getattr(actor_type, "public_context", first.M.public_context),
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
        dict(index=task["index"], initial=1 if getattr(execution, "organization_id", None) == "S1" else 2,
             organization_id=getattr(execution, "organization_id", "FREE2")),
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
        if hasattr(world, "outstanding_exit_work"):
            from proworksim import software_work_lifecycle

            projection = software_work_lifecycle.summarize(world, history=True)
            atomic_write(Path(output) / "work-lifecycle.json", json_bytes(projection))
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
