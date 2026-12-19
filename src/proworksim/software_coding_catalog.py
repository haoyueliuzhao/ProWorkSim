"""One coding tool contract shared by the executor, the SDK and the member view."""

from copy import deepcopy
from . import software_coding_surface as surface
from .software_benchmark_public_tests_v110 import SELECTION_SCHEMA
from .software_role_baseline_runtime_v141 import (
    PRIVATE_TOOLS,
    CONTROL_TOOLS,
    _specialize_definitions,
)
from jsonschema import Draft202012Validator


def text(limit=None):
    return dict(type="string", minLength=1, **({"maxLength": limit} if limit else {}))


def number(lower=1, upper=None):
    return dict(type="integer", minimum=lower, **({"maximum": upper} if upper else {}))


def tool(name, description, required="", **fields):
    schema = dict(
        type="object",
        properties=deepcopy(fields),
        required=required.split(),
        additionalProperties=False,
    )
    return dict(name=name, description=description, parameters=schema)


def definitions(pool):
    cursor = dict(
        type=["string", "null"],
        description="Copy next_cursor from the same query and source. Omit on first page.",
    )
    raw = dict(type="string")
    package = dict(**text(64), description="Work package ID from your current assignment.")
    status = tool(
        "dynamic_status",
        surface.DESCRIPTIONS["dynamic_status"],
        view=dict(type="string", enum=["current", "package", "organization"]),
        task_id=text(),
        after_sequence=number(0),
        limit=number(1, 32),
    )
    status["parameters"]["allOf"] = [
        {
            "if": {"required": ["view"], "properties": {"view": {"const": "package"}}},
            "then": {"required": ["task_id"]},
        },
        {
            "if": {"required": ["task_id", "view"]},
            "then": {"properties": {"view": {"const": "package"}}},
        },
        *[
            {
                "if": {"required": [name]},
                "then": {"required": ["view"], "properties": {"view": {"const": "organization"}}},
            }
            for name in ("after_sequence", "limit")
        ],
    ]
    return [
        tool(
            "list_files",
            "List the current workspace or an accessible patch. Filter by repository-relative path_prefix. Follow next_cursor for later pages.",
            patch_id=text(),
            cursor=cursor,
            path_prefix=text(),
        ),
        tool(
            "read_file",
            "Read a repository-relative path. Optional patch_id reads a published version. Use a one-based start_line or a returned cursor, never both. Pages are bounded.",
            "path",
            path=text(),
            start_line=number(),
            max_lines=number(),
            patch_id=text(),
            cursor=cursor,
        ),
        tool(
            "search_file",
            "Find literal text in one workspace file.",
            "path text",
            path=text(),
            text=text(),
            cursor=cursor,
        ),
        tool(
            "replace_file",
            "Replace one exact, unique, nonempty occurrence of old with new in your current file. Include enough surrounding lines to disambiguate.",
            "path old new",
            path=text(),
            old=text(),
            new=raw,
        ),
        tool(
            "write_file",
            "Replace an existing file in full. Never write back a partial page. For an intentional risky rewrite repeat the identical proposal with confirm_overwrite from the warning.",
            "path text",
            path=text(),
            text=raw,
            confirm_overwrite=raw,
        ),
        tool(
            "diff_workspace",
            "Read the changes in your workspace against the starting tree.",
            cursor=cursor,
        ),
        tool(
            "recover_candidate",
            "Compare an earlier version of YOUR workspace, restore it as a new version, or undo the latest merge before another edit (including after a regression). Use current and version from candidate_history. Does not publish or submit.",
            "current version mode",
            current=text(64),
            version=text(64),
            mode=dict(type="string", enum=["compare", "restore", "undo_merge"]),
        ),
        tool(
            "resolve_conflict",
            "On one recorded conflict path keep either the local or incoming side of all marked blocks. Preserve all other lines. Inspect before choosing, then recheck.",
            "current path side",
            current=text(64),
            path=text(512),
            side=dict(type="string", enum=["local", "incoming"]),
        ),
        tool(
            "fix_patch",
            surface.DESCRIPTIONS["fix_patch"],
            "message",
            task_ids=dict(type="array", items=text(), minItems=0, uniqueItems=True),
            message=dict(type="string", maxLength=4000),
        ),
        tool(
            "integrate_patch",
            surface.DESCRIPTIONS["integrate_patch"],
            "patch_id",
            patch_id=text(),
            structure=dict(
                type="object",
                additionalProperties=False,
                required=["current", "choices"],
                properties=dict(
                    current=text(64),
                    choices=dict(
                        type="array",
                        minItems=1,
                        items=dict(
                            type="object",
                            additionalProperties=False,
                            required=["path", "side"],
                            properties=dict(
                                path=text(), side=dict(type="string", enum=["local", "incoming"])
                            ),
                        ),
                    ),
                ),
            ),
        ),
        tool(
            "run_tests",
            "Run public checks on the current version. Omit selection for the configured suite. Match the public frontend. Use pytest paths or node IDs, Django dotted labels relative to tests/, or SymPy test paths. evidence_id selects previously adopted immutable evidence.",
            selection=SELECTION_SCHEMA,
            evidence_id=raw,
        ),
        tool(
            "submit_integration",
            "Signer only. Submit your current integrated tree. Tests and open packages are advisory. Resolve conflicts first.",
        ),
        tool(
            "send_message",
            "Send a note to a peer. task_id is optional. Only message_sequence confirms delivery.",
            "recipient body",
            recipient=dict(type="string", enum=list(pool)),
            task_id=text(),
            body=text(4000),
        ),
        surface.organization_tool(),
        tool(
            "read_work_event",
            "Read a visible event by sequence number.",
            "sequence",
            sequence=number(),
        ),
        tool(
            "read_test_result",
            surface.DESCRIPTIONS["read_test_result"],
            "report_id",
            report_id=text(128),
            cursor=text(128),
        ),
        tool(
            "create_file",
            "Create a new writable UTF-8 file. Existing paths cannot be overwritten.",
            "path text",
            path=text(),
            text=raw,
        ),
        tool("delete_file", "Delete an existing writable file.", "path", path=text()),
        tool(
            "rename_file",
            "Move a writable file to an unused repository-relative path.",
            "path new_path",
            path=text(),
            new_path=text(),
        ),
        tool(
            "read_task",
            "Read the original public issue. Follow next_cursor if truncated.",
            cursor=cursor,
        ),
        tool(
            "search_repository",
            "Search for literal text in your workspace. A partial page with no matches is inconclusive. Follow continue_search.",
            "text",
            text=text(200),
            path_prefix=text(),
            cursor=cursor,
        ),
        tool("begin_work", surface.DESCRIPTIONS["begin_work"], "task_id", task_id=package),
        tool(
            "complete_work",
            "Release a prerequisite for downstream edits after a passing check on this version. Omit patch_id to bind the current version. Signing does not require closure.",
            "task_id",
            task_id=package,
            patch_id=text(64),
        ),
        status,
        tool(
            "reopen_work",
            "Reopen completed work before revising it. Prior evidence remains historical.",
            "task_id reason",
            task_id=package,
            reason=text(2000),
        ),
        tool(
            "complete_evidence",
            "Release non-code evidence for downstream work. Supply all requirement IDs and your latest passing same-version test_sequence.",
            "task_id requirements test_sequence reason",
            task_id=package,
            requirements=dict(
                type="array", items=text(64), minItems=1, maxItems=8, uniqueItems=True
            ),
            test_sequence=number(),
            reason=text(2000),
        ),
        tool(
            "adopt_evidence",
            "Open the exact published evidence for review without altering your workspace.",
            "evidence_id",
            evidence_id=text(64),
        ),
        tool(
            "review_evidence",
            "Record a verdict on adopted evidence after testing that version.",
            "evidence_id decision reason",
            evidence_id=text(64),
            decision=dict(type="string", enum=["accept", "request_changes"]),
            reason=text(2000),
        ),
        tool(
            "open_patch_review",
            "Open an authorized version for read-only review. This does not merge it.",
            "patch_id",
            patch_id=text(64),
        ),
        tool(
            "run_patch_review_tests",
            "Run public checks on a previously opened patch without changing your workspace.",
            "patch_id",
            patch_id=text(64),
            selection=SELECTION_SCHEMA,
        ),
        tool(
            "locate_work",
            "Locate relevant code and references in your workspace or a published version.",
            "query",
            query=text(2000),
            patch_id=text(),
            task_id=raw,
            limit=number(1, 12),
            max_chars=number(1500, 12000),
        ),
        tool(
            "record_public_check",
            "Describe a behavior checked by your own executed test on this exact version. Use the reported sequence and path. This does not certify correctness.",
            "requirement_id public_input expected_result",
            requirement_id=text(2000),
            test_sequence=number(),
            check_path=text(2000),
            public_input=text(2000),
            expected_result=text(2000),
        ),
    ]


class Catalog:
    def __init__(self, pool, dynamic):
        self.names = surface.worker_tools(dynamic)
        self.world = {row["name"]: row for row in definitions(pool) if row["name"] in self.names}
        private = [row for row in [*PRIVATE_TOOLS, *CONTROL_TOOLS] if row["name"] in self.names]
        self.validators = {
            name: Draft202012Validator(row["parameters"]) for name, row in self.world.items()
        }
        self.sdk = _specialize_definitions(deepcopy([*self.world.values(), *private]))
        if len(self.sdk) != len(self.names) or {r["name"] for r in self.sdk} != self.names:
            raise ValueError("Inconsistent coding tool catalog")

    def wire(self):
        return [dict(type="function", function=deepcopy(row)) for row in self.sdk]

    def validate(self, w, name, args):
        if name not in self.world:
            w.org_reject("Choose an available world action.", "tool_not_enabled")
        error = next(self.validators[name].iter_errors(args), None)
        if error is not None:
            w.org_reject(f"{error.json_path} {error.message[:280]}", "public_argument_schema")
