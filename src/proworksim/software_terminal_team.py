"""Opt-in local Worker interface. Terminal access belongs to Workers only."""

from copy import deepcopy
from types import SimpleNamespace
from jsonschema import Draft202012Validator
from . import software_private_terminal as shell
from . import software_team_v337 as current
from . import software_coding_router as router
from .software_fixed_organization_clone_v131 import clone_function

base = current.base


class Catalog(base.old.tools.Catalog):
    def __init__(self, pool, dynamic):
        super().__init__(pool, dynamic)
        self.names = self.names | {"terminal"}
        self.world["terminal"] = deepcopy(shell.SPEC)
        self.sdk.insert(len(self.world) - 1, deepcopy(shell.SPEC))
        self.validators["terminal"] = Draft202012Validator(shell.SPEC["parameters"])


class Strategy(current.Strategy):
    @property
    def worker_tool_names(self):
        return super().worker_tool_names | {"terminal"}


def project(shown, body, snapshots, s, limit):
    available = bool(s.get("editable")) and not body["decision_context"].get("conflicts")
    current.wire(shown, body, snapshots, s, limit)
    spec = deepcopy(shell.SPEC)
    if not available:
        spec["parameters"]["properties"]["mode"]["enum"] = ["scratch"]
        spec["description"] = (
            "Run bash on a disposable copy of your current version. Only scratch is available. Files and shell state reset. No network or publishing. Output is a personal observation."
        )
    shown["tools"].append(dict(type="function", function=spec))


def apply_delta(w, actor, prior, changes):
    shell.validate_delta(changes)
    if not changes:
        return {}
    obj, version, before = w._bundle(actor, write=True)
    if prior != w.org_current_identity(actor) or w._conflicts(actor):
        w.org_reject("Workspace changed or conflicts remain. Nothing imported.", "terminal_stale")
    after = deepcopy(before)
    for path, text in changes.items():
        w._writable(path)
        exists = path in before["files"]
        if exists:
            w._text_entry(before, path)
        action = "delete_file" if text is None else ("write_file" if exists else "create_file")
        router.scope.check_edit(w, actor, action, dict(path=path))
        if text is None:
            del after["files"][path]
            del after["entry_metadata"][path]
        else:
            after["files"][path] = text
            if not exists:
                after["entry_metadata"][path] = dict(kind="file", mode="100644", encoding="utf-8")
    task = router.prepare_edit(w, actor, "write_file", dict(path=next(iter(changes))))
    result = w._save_edit(
        actor, obj, version, before, after, operation="terminal", paths=sorted(changes)
    )
    authors = w.dynamic()["work"][task]["authors"]
    if actor not in authors:
        authors.append(actor)
    w._event_dynamic(
        actor,
        "work_performed",
        task_id=task,
        tool="terminal",
        source_reference=result["source_reference"],
    )
    router.contract.findings.changed_version(w, actor)
    return result


def profile(image):
    """Bind the immutable task image in the controller, never in model arguments."""

    class World(current.World):
        def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
            if tool != "terminal":
                return super()._tool_project_action(
                    actor, project_id, tool, arguments, interface_profile
                )
            self._guard(actor, project_id)
            self._validate_arguments(tool, arguments)
            if arguments["mode"] == "edit" and (
                not self._editable_packages(actor) or self._conflicts(actor)
            ):
                self.org_reject(
                    "Use scratch to run without importing changes.", "terminal_scratch_only"
                )
            prior = self.org_current_identity(actor)
            try:
                report = shell.run(image, self._bundle(actor)[2], **arguments)
                changes = report.pop("changes")
                if arguments["mode"] == "scratch" and changes:
                    raise ValueError("Unexpected scratch writeback")
                saved = apply_delta(self, actor, prior, changes)
            except (ValueError, KeyError, OSError) as exc:
                self.org_reject(str(exc)[:500], "terminal_not_imported")
            after = self.org_current_identity(actor)
            self._event(
                actor,
                "terminal",
                before=prior["source_reference"],
                source_reference=after["source_reference"],
                command_sha256=report["command_sha256"],
                exit_code=report["exit_code"],
                mode=arguments["mode"],
                changed_paths=sorted(changes),
            )
            return dict(
                **report,
                **saved,
                before=prior,
                after=after,
                saved=bool(changes),
                mode=arguments["mode"],
                public_test_receipt=False,
            )

    coding = SimpleNamespace(**{**vars(base.coding), "project": project})
    workflow = clone_function(
        current.workflow,
        {
            **current.workflow.__globals__,
            "World": World,
            "coding": coding,
            "catalog": SimpleNamespace(Catalog=Catalog),
        },
    )
    return SimpleNamespace(
        **{**vars(base), "World": World, "Strategy": Strategy, "workflow": workflow}
    )
