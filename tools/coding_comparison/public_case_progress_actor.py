"""An opt-in managed public test actor. Its suite verdict, grader and member rights stay native."""

from pathlib import Path
from proworksim import software_public_case_progress as parser
from proworksim.software_fixed_organization_clone_v131 import clone_function
from run_managed_coding import Actor

OBS = Path(__file__).resolve().parents[1] / "public_test_sympy_progress.py"
PACKAGE = "/opt/pws-runtime/project/src/proworksim/"
RETENTION = PACKAGE + "software_public_test_retention_v203_2_3_r5.py"
HOOK = b"""
from .software_public_case_progress import completed_cases as _completed_calls
_native_retaining_executor = retaining_executor
def retaining_executor(retention_root, *, binding, root=None):
    execute = _native_retaining_executor(retention_root, binding=binding, root=root)
    retain = execute.__globals__['_retain']
    def with_completed(report, log, **kwargs):
        receipt = retain(report, log, **kwargs)
        if kwargs['timed_out']:
            receipt['completed_named_calls'] = _completed_calls(
                report, token=kwargs['token'], pgid=kwargs['process'].pid)
        return receipt
    execute.__globals__['_retain'] = with_completed
    return execute
"""


def actor_class(*, progress, command_seconds=None):
    base = Actor.start.__globals__

    def contract(config):
        if command_seconds is not None:
            if (
                type(command_seconds) is not int
                or not 0 < command_seconds <= config["public_test_entry"]["timeout_seconds"]
            ):
                raise ValueError("Diagnostic command limit exceeds the original")
            config["public_test_entry"]["timeout_seconds"] = command_seconds
        return base["contract_for_actor"](config)

    def upload(container, files):
        if progress:
            body, mode = files[RETENTION]
            files = {
                **files,
                RETENTION: (body + HOOK, mode),
                PACKAGE + "software_public_case_progress.py": (
                    Path(parser.__file__).read_bytes(),
                    0o444,
                ),
            }
        return base["upload"](container, files)

    class DiagnosticActor(Actor):
        start = clone_function(
            Actor.start, {**base, "contract_for_actor": contract, "upload": upload}
        )

        @staticmethod
        def public_unittest_observer(original):
            native = Actor.public_unittest_observer(original)
            if not progress:
                return native
            return (
                native
                + b"\n"
                + OBS.read_bytes()
                + b"\n_previous_sympy_install = _install_sympy\ndef _install_sympy(module):\n    install_sympy_progress(module, _previous_sympy_install)\n"
            )

        def test(self, *, files, entry_metadata, request):
            result = super().test(files=files, entry_metadata=entry_metadata, request=request)
            ex = result["execution"]
            recorded = (
                (result.get("test_evidence") or {})
                .get("retained_journal", {})
                .get("completed_named_calls", {})
            )
            if ex.get("timed_out") and recorded.get("status") == "observed":
                result["verification_diagnostics"].append(
                    dict(
                        kind="completed_named_tests_before_group_timeout",
                        actor_id=request["actor_id"],
                        source_reference=ex["source_reference"],
                        candidate_tree=ex["input_tree_sha256"],
                        nodes=recorded["nodes"],
                        full_group_status=result["validation_status"],
                        remaining_status="unobserved",
                    )
                )
            return result

    return DiagnosticActor
