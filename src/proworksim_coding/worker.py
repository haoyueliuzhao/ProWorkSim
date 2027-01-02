"""Runs entirely inside one isolated benchmark actor, once per member."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

# Inside the isolated SDK this file is executed with the helper prepended.
if __name__ != "__main__":
    from .public_checks import (
        check_public,
        test_index,
        public_schema,
        public_arguments,
        public_contract,
        checked_public,
        bounded_public,
        PUBLIC_MAX_SECONDS,
    )
    from .runtime_contract import (
        bind_surface,
        check_surface,
        retry_empty_choice,
        reconsider_decline,
        share_error,
        evidence_contract,
        evidence_error,
    )

REPO = Path.cwd()


def git(*args, env=None):
    # Only retry a fork that never created a child. Never replay a tool or a failed Git action.
    for delay in (0, 0.25, 0.5, 1, 2, 4, 8):
        if delay:
            time.sleep(delay)
        try:
            return subprocess.check_output(["git", *args], cwd=REPO, env=env)
        except BlockingIOError as exc:
            if exc.errno != 11 or delay == 8:
                raise


def snapshot():
    # Use the real index as input (including staged new files), never update it.
    with tempfile.TemporaryDirectory() as d:
        index = Path(d) / "index"
        real = REPO / git("rev-parse", "--git-path", "index").decode().strip()
        if real.is_file():
            shutil.copyfile(real, index)
        env = dict(os.environ, GIT_INDEX_FILE=str(index))
        # Without --directory, Git reports an untracked embedded worktree
        # as a single trailing-slash record. It is neither a source file nor
        # a tracked submodule. An unborn HEAD would abort add; a committed
        # HEAD would silently introduce a new gitlink in the proposed patch.
        untracked = git("ls-files", "--others", "--exclude-standard", "-z", env=env)
        scratch = [
            ":(top,exclude,literal)" + os.fsdecode(path[:-1])
            for path in untracked.split(b"\0")
            if path.endswith(b"/")
        ]
        git("add", "-A", "--", ".", *scratch, env=env)
        return git("write-tree", env=env).decode().strip()


def manifest(base, tree):
    """Versioned file identities including deletes and mode changes. Paths are data only."""
    raw = git("diff-tree", "--no-renames", "--no-abbrev", "--raw", "-r", "-z", base, tree, "--")
    fields = raw.split(b"\0")[:-1]
    return {
        os.fsdecode(path): f"{meta.split()[1].decode()}:{meta.split()[3].decode()}"
        for meta, path in zip(fields[::2], fields[1::2])
    }


def import_candidate(base, tree, digest, raw):
    """Store a peer tree in this private Git database. No checkout, HEAD or index mutation."""
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("peer digest mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "review.idx"))
        git("read-tree", base, env=env)
        if raw:
            subprocess.run(
                ["git", "apply", "--cached", "--binary", "-"],
                input=raw,
                cwd=REPO,
                env=env,
                check=True,
                capture_output=True,
                timeout=40,
            )
        got = git("write-tree", env=env).decode().strip()
        if got != tree:
            raise ValueError("peer tree mismatch")
        return got


def apply_delivery(base, before, entry, inbox, previous=None):
    """Preflight against both the immutable task base and the consumer's exact checkout."""
    digest = entry["digest"]
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("invalid artifact ID")
    file = inbox / (digest + ".patch")
    if file.is_symlink() or not file.is_file():
        raise ValueError("attachment unavailable")
    raw = file.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("attachment changed")
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / "dry.index"))

        def preview(tree):
            git("read-tree", tree, env=env)
            subprocess.run(
                ["git", "apply", "--cached", "--binary", "-"],
                input=raw,
                cwd=REPO,
                env=env,
                check=True,
                capture_output=True,
            )
            return git("write-tree", env=env).decode().strip()

        target = preview(base)
        if target != entry["tree"]:
            raise ValueError("wrong origin or artifact version")
        incoming = manifest(base, target)
        local = manifest(base, before)
        if not incoming or incoming.items() <= local.items():
            raise ValueError("already present")
        if incoming.keys() & local.keys():
            # Fast update only when every overlapping file is exactly the
            # last accepted version from this producer, including its mode.
            if not previous:
                raise ValueError("overlapping edits; inspect and reconcile manually")
            prior = manifest(base, previous)
            if (
                not prior.keys() <= incoming.keys()
                or not prior.items() <= local.items()
                or (incoming.keys() & local.keys()) != prior.keys()
            ):
                raise ValueError("overlapping local edits; reconcile manually")
            raw = git(
                "diff",
                "--no-textconv",
                "--no-ext-diff",
                "--full-index",
                "--binary",
                previous,
                target,
                "--",
            )

        expected = preview(before)
        if manifest(base, expected) != local | incoming:
            raise ValueError("unexpected staged changes")
        if snapshot() != before:
            raise ValueError("checkout changed; inspect it again")
        subprocess.run(
            ["git", "apply", "--check", "--binary", "-"],
            cwd=REPO,
            input=raw,
            capture_output=True,
            check=True,
        )
        subprocess.run(
            ["git", "apply", "--binary", "-"], cwd=REPO, input=raw, capture_output=True, check=True
        )
        if snapshot() != expected:
            raise RuntimeError("application differed from preflight")
        return expected


def publication(base):
    tree = snapshot()
    raw = git(
        "diff", "--no-ext-diff", "--no-textconv", "--full-index", "--binary", base, tree, "--"
    )
    return dict(
        tree=tree,
        digest=hashlib.sha256(raw).hexdigest(),
        patch=base64.b64encode(raw).decode(),
        manifest=manifest(base, tree),
        additions=[
            os.fsdecode(p)
            for p in git(
                "diff-tree",
                "--no-renames",
                "--name-only",
                "--diff-filter=A",
                "-r",
                "-z",
                base,
                tree,
                "--",
            ).split(b"\0")
            if p
        ],
    )


def target(value, peers):
    # Never redirect an explicit wrong address, even on two-person teams.
    if not value and len(peers) == 1:
        return peers[0]
    return value if value in peers else None


def script_command(command, *, seconds=None):
    """Compile one literal script creation + its invocation into a Bash AND-list."""
    if not isinstance(command, str) or "<<" not in command or "\n" not in command:
        return None
    command = command.strip()
    if "\n" not in command:
        return None
    head, body = command.split("\n", 1)
    path = r"""(?P<path>["']?(?:[./a-zA-Z0-9_+-]+)["']?)"""
    marker = r"""<<[ \t]*(?P<quote>['"]?)(?P<tag>[a-zA-Z_][a-zA-Z_0-9]*)(?P=quote)"""
    output = r">[ \t]*" + path
    match = re.fullmatch(r"cat[ \t]+" + output + r"[ \t]+" + marker, head)
    if not match:
        match = re.fullmatch(r"cat[ \t]+" + marker + r"[ \t]+" + output, head)
    if not match:
        return None
    filename = match["path"].strip("'\"")
    if (
        not filename
        or filename.startswith("-")
        or match["path"] not in (filename, "'" + filename + "'", '"' + filename + '"')
    ):
        return None
    lines = body.split("\n")
    if len(lines) < 2 or lines[-2] != match["tag"] or match["tag"] in lines[:-2]:
        return None
    run = lines[-1].strip()
    args = run.split()
    if len(args) != 2 or not re.fullmatch(
        r"(?:python(?:[23](?:[.]\d+)?)?|bash|sh|node|ruby)", args[0]
    ):
        return None
    if args[1] not in (filename, "'" + filename + "'", '"' + filename + '"'):
        return None
    # Bash consumes the heredoc after the complete command line. Do not run
    # a stale file if redirection or writing fails. Never edit the body.
    # Only bound the newly written script, never the persistent shell.
    # Keep the original bytes, signal failure and let the SDK take another turn.
    if seconds is not None:
        if type(seconds) is not int or seconds < 1:
            raise ValueError("invalid script timeout")
        run = f"timeout -k 5s {seconds}s " + run
    return head + " && " + run + "\n" + "\n".join(lines[:-1])


def recover_terminal(response, busy, changes):
    """Never run a replacement shell command or infer a test result from a previous job."""
    for call in response["choices"][0]["message"].get("tool_calls") or []:
        fn = call["function"]
        if fn["name"] != "terminal":
            continue
        try:
            args = json.loads(fn["arguments"])
        except (ValueError, TypeError):
            continue
        if (
            not isinstance(args, dict)
            or args.get("is_input")
            or args.get("reset")
            or not args.get("command")
        ):
            continue
        if args["command"] in ("C-c", "C-d"):
            args["is_input"] = True
            changes.append("terminal_requested_input")
        elif busy == 1:
            args = dict(
                command="", timeout=8, summary="Poll previous command. New command not executed."
            )
            changes.append("terminal_poll")
        else:
            # Two rejected dispatches, including an unsuccessful poll. Only the
            # actor's private foreground job can receive this key.
            args = dict(
                command="C-c",
                is_input=True,
                summary="Interrupt stuck foreground job. New command not executed.",
            )
            changes.append("terminal_interrupt")
        fn["arguments"] = json.dumps(args)


def protect_session(response, changes):
    """Defensive adapter for malformed final text and known broad terminal cleanup requests."""
    for choice in response.get("choices", []):
        message = choice["message"]
        if not message.get("tool_calls") and re.fullmatch(
            r"(?:</(?:parameter|function|tool_call)>\s*)+", (message.get("content") or "").strip()
        ):
            message["content"] = None  # native SDK no-content recovery; never fabricate a finish
            changes.append("malformed_response")
        for call in message.get("tool_calls") or []:
            fn = call.get("function", {})
            if fn.get("name") != "terminal":
                continue
            try:
                args = json.loads(fn["arguments"])
            except (TypeError, ValueError, KeyError):
                continue
            cmd = args.get("command") if isinstance(args, dict) else None
            if isinstance(cmd, str) and re.search(
                r"(?:^|[;&|\n])\s*(?:/[^\s]*/)?(?:pkill|killall)\b", cmd
            ):
                fn["arguments"] = json.dumps(
                    {
                        "command": "echo 'Broad process stop was not executed. Stop only your own specific test using its PID.' >&2 && false"
                    }
                )
                changes.append("blocked_broad_process_stop")


def prepare_scripts(response, changes, *, seconds=120):
    for choice in response.get("choices", []):
        if choice.get("finish_reason") == "length":
            continue
        for call in choice["message"].get("tool_calls") or []:
            fn = call["function"]
            if fn["name"] != "terminal":
                continue
            try:
                args = json.loads(fn["arguments"])
            except (KeyError, TypeError, ValueError):
                continue
            if not isinstance(args, dict) or args.get("is_input") or args.get("reset"):
                continue
            raw = args.get("command")
            joined = script_command(raw, seconds=seconds)
            if joined is None:
                continue
            from openhands.tools.terminal.utils.command import (
                split_bash_commands,
                parse,
            )

            if (
                parse(raw).has_error
                or len(split_bash_commands(raw)) != 2
                or parse(joined).has_error
                or len(split_bash_commands(joined)) != 1
            ):
                continue
            fn["arguments"] = json.dumps(dict(args, command=joined), ensure_ascii=False)
            changes.append(
                dict(
                    call=call.get("id"),
                    original=hashlib.sha256(raw.encode()).hexdigest(),
                    timeout_seconds=seconds,
                    executed=hashlib.sha256(joined.encode()).hexdigest(),
                )
            )


def local_materials(inbox, received, tree, public_tests):
    """Rebuild the recipient's own references even after history condensation."""
    data = dict(checkout_tree=tree, public_tests=public_tests)
    if not public_tests:
        data["runner_note"] = (
            "No pinned public launcher. Inspect the repository's test instructions."
        )
    patches = {}
    for fid, item in received.items():
        digest = item.get("digest")
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            continue
        path = inbox / (digest + ".patch")
        try:
            available = (
                not path.is_symlink()
                and path.is_file()
                and hashlib.sha256(path.read_bytes()).hexdigest() == digest
            )
        except OSError:
            available = False
        patches[fid] = dict(
            author=item["author"],
            tree=item["tree"],
            matches_checkout=tree == item["tree"],
            file=str(path) if available else None,
        )
    if patches:
        data.update(
            received_patches=patches,
            patch_note="Tree IDs identify content, not commits to fetch or look up. Use the local .patch directly, without copying it into the repository. If the tree already matches, do not reapply. Otherwise inspect it, protect your own edits, and use git apply --check then git apply from the repository root when safe. A null file means unavailable. Request another copy if needed.",
        )
    return data


def project_wire(request, routing, materials=None):
    """Operate on the serialized request only. Do not mutate SDK history or cached tools."""
    if not request.get("tools"):
        return request
    tools = []
    for tool in request["tools"]:
        fn = tool["function"]
        if fn["name"] == "finish" and routing.get("flow"):
            fn["parameters"]["additionalProperties"] = False
            fn["description"] += (
                " Use message (required) and optional summary only. Never pass timeout."
            )
        if fn["name"] == "apply_artifact":
            keys = routing.get("available_artifacts", [])
            if not keys:
                continue
            fn["parameters"]["properties"]["finding"] = dict(type="string", enum=keys)
        if fn["name"] == "public_test" and routing.get("flow") and not routing["direct"]:
            fn["description"] = fn["description"].replace(
                "Report differences and limitations with share.",
                "Record differences and limitations.",
            )
        if fn["name"] == "public_test" and routing.get("work_gap"):
            public_contract(
                fn,
                materials.get("review_targets", {}) if routing.get("evidence_arm") else (),
                peer_search=routing.get("four_views", False),
            )
            if routing.get("check_requirements"):
                fn["parameters"]["properties"]["requirement"]=dict(type="string",enum=routing["check_requirements"],description="Optional public quote this check is meant to test. Does not certify coverage.")
                fn["description"] += " Compare can copy one new local test_*.py to both versions. For Django use tests/<existing_app>/test_*.py with unittest.TestCase and a test_ method. Check the same behavior fails before and passes after, separately from regressions."
                fn["parameters"]["properties"]["target"]["description"] += " Compare also accepts a new local test path."
            if routing.get("team_review") and "finding" in fn["parameters"]["properties"]:
                fn["description"] += (
                    " For a peer comparison, target may also be one new local test_*.py file in your checkout. It is copied unchanged into temporary base and peer trees. Existing files cannot be overridden."
                )

        elif fn["name"] == "public_test":
            props = fn["parameters"]["properties"]
            props["mode"] = dict(
                type="string",
                enum=["find", "run", "compare"],
                description="find lists names only, run checks local, compare runs base then local (once if identical).",
            )
            props["target"] = dict(
                type="string",
                description="For find use search words. For run or compare supply a single exact target from suggested_public_targets or find, without flags.",
            )
            if routing.get("evidence_arm"):
                choices = list(materials.get("review_targets", {}))
                if choices:
                    props["finding"] = dict(
                        type="string",
                        enum=choices,
                        description="Optional exact peer snapshot. Use compare with this ID for base vs that candidate, without changing your checkout.",
                    )
                    fn["description"] += (
                        " For a peer version pass finding and compare. Omit finding for local."
                    )
                else:
                    props.pop("finding", None)
            if routing.get("owner_feedback"):
                if not routing.get("evidence_arm"):
                    props.pop("finding", None)
                public_schema(fn)
            else:
                props.pop("rejection", None)
                props.pop("timeout", None)
        if fn["name"] in ("record_evidence", "assess_finding"):
            contract = evidence_contract(routing)
            if not contract or contract["name"] != fn["name"]:
                continue
            fn.update(contract)
        if fn["name"] == "terminal":
            fn["description"] += (
                " One command per call. Use file_editor then terminal for scripts. For public checks use the launcher if available with a focused repository target. Run it directly to preserve exit status and the summary. Do not mask failure with a pipe or || true."
            )
        if fn["name"] in ("share", "request_channel"):
            direct = fn["name"] == "share"
            choices = routing["direct" if direct else "requestable"]
            if not choices:
                continue
            params = fn["parameters"]
            params["properties"]["recipient"] = dict(
                type="string",
                enum=choices,
                description="Current member ID, never a role or yourself.",
            )
            required = [key for key in params.get("required", []) if key != "recipient"]
            if not direct or len(choices) > 1:
                required.append("recipient")
            else:
                fn["description"] += (
                    " Omit recipient for the only available destination " + choices[0] + "."
                )
            if direct and routing.get("requirements"):
                props = params["properties"]
                fn["description"] = (
                    "When you find a defect or blocker, send it promptly before extra investigation. State the observed behavior, basis and limits. Reference the original finding only when replying to its author. attach_patch=true sends the current diff, not your private history or a test certificate."
                    + (
                        " Recipient may be omitted for the sole destination " + choices[0] + "."
                        if len(choices) == 1
                        else ""
                    )
                )
                descriptions = {
                    "message": "Required. What did you find, what was expected, and what remains uncertain?",
                    "attach_patch": "Optional boolean (default false). Attach the current diff from the original base. Omit for a report alone.",
                    "alternative": "Optional competing explanation or other approach, explicitly a hypothesis.",
                    "confidence": "Optional text. Explain how certain you are and why.",
                }
                for key, description in descriptions.items():
                    if key in props:
                        props[key]["description"] = description
                props["evidence"] = dict(
                    type="string",
                    description="Actual command or inspection, observed result, counterexample or setup error. Distinguish a simulation from a repository test.",
                )
                props["version"] = dict(
                    type="string",
                    description="Optional version you examined, as a claim only. The system stamps the sending checkout independently.",
                )
                props["requirement"] = dict(
                    type="string",
                    enum=routing["requirements"],
                    description="Exact public ID when known. Otherwise omit.",
                )
                props["disposition"] = dict(
                    type="string",
                    enum=["checked", "adopted", "rejected"],
                    description="Report your own action only. checked means examined, not passed. adopted means incorporated into your checkout. rejected means declined. Omit without reply_to.",
                )
                if routing["reply_ids"]:
                    props["reply_to"] = dict(
                        type="string",
                        enum=routing["reply_ids"],
                        description="Only reply to a finding from this recipient. Omit if unrelated.",
                    )
                else:
                    props.pop("reply_to", None)
                    props.pop("disposition", None)
            if direct and routing.get("aligned"):
                params["properties"]["needs_input"] = dict(
                    type="string",
                    enum=["patch", "report"],
                    description="Optional. Only when this missing product from the recipient blocks your work. Describe the blocker in message. Reply to a blocked request via reply_to. Ordinary feedback omits this.",
                )
            else:
                params["properties"].pop("needs_input", None)
            if direct and routing.get("revision_basis"):
                params["properties"]["adjustment"] = dict(
                    type="string",
                    minLength=1,
                    maxLength=320,
                    description=f"Optional requested change to B's work or inputs. Describe the problem in message. Automatically linked to your last observation E{routing['revision_basis']}. No approval is implied.",
                )
            else:
                params["properties"].pop("adjustment", None)
            params["required"] = required
        tools.append(tool)
    if routing.get("final_choice"):
        tools = [x for x in tools if x["function"]["name"] == "finish"]
        request["tool_choice"] = "auto"
    request["tools"] = tools
    if routing.get("reliable"):
        routing["context"] = bind_surface(routing, tools, materials)
    if materials is not None:
        request["messages"].append(
            dict(
                role="user", content="LOCAL WORKSPACE\n" + json.dumps(materials, ensure_ascii=False)
            )
        )
    request["messages"].append(dict(role="user", content=routing["context"]))
    if routing.get("reliable"):
        check_surface(request)
    return request


def finish_item(item, recipient, sent):
    # Reuse a previously transferred snapshot. Preserve new explanatory text.
    if not item["patch"] or (recipient, item["digest"]) in sent:
        return {"tree": item["tree"]}
    return item


def plain_stop(response):
    choices = response.get("choices") or []
    if len(choices)!=1 or choices[0].get("finish_reason") != "stop":
        return False
    msg=choices[0].get("message") or {}
    return not any(msg.get(k) for k in ("tool_calls","function_call","refusal"))


def main():
    # Keep model traffic off the task network. Agent stdout belongs in the log.
    pipe = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)

    def emit(**fields):
        print(json.dumps(fields), file=pipe, flush=True)

    cfg = json.loads(input())
    capture386 = CommandCapture(cfg["pytest_sensor"],cfg.get("mocha_sensor")) if cfg.get("pytest_sensor") else None
    base = snapshot()
    if base != cfg["tree"] or git("rev-parse", "HEAD").decode().strip() != cfg["head"]:
        raise ValueError("Image does not match pinned public task")

    from openhands.sdk import Agent, Conversation, LLM
    from openhands.sdk.tool import Tool, register_tool
    from openhands.sdk.tool.tool import (
        Action,
        Observation,
        ToolDefinition,
        ToolExecutor,
    )
    from openhands.tools.preset.default import get_default_condenser, get_default_tools
    from litellm import ModelResponse
    import openhands.sdk.llm.llm as sdk_llm

    class Boundary(BaseException):
        pass

    stop_retried = False
    catalog = {}
    public_runs = []
    check_cache = {}
    current_request = None
    test_audit = []
    evidence_notes = []
    evidence_errors = []
    imported = {}

    def options():
        if before not in catalog:
            catalog.clear()
            catalog[before] = test_index(base, before, cfg["public_tests"], cfg["issue"])
        return catalog[before]

    busy = 0
    recovery_notice = None
    deciding = False

    def complete(**kw):
        nonlocal deciding, busy, recovery_notice, current_request, stop_retried
        request = {
            k: kw[k]
            for k in ("messages", "tools", "tool_choice", "max_tokens")
            if kw.get(k) is not None
        }
        request = json.loads(json.dumps(request, default=lambda x: x.model_dump(exclude_none=True)))
        if routing:
            if request.get("tools"):
                visible = attachments
                if routing.get("four_views"):
                    visible = {k: v for k, v in attachments.items() if k in routing["permitted"]}
                materials = local_materials(inbox, visible, before, cfg.get("public_tests"))
                if cfg.get("verification"):
                    materials.update(
                        suggested_public_targets=options()[1],
                        verification_guide="Suggestions are filename matches only. Use public_test find with a function or class name to search test contents. Copy an exact target into compare. Check the behavior and version. Zero cases, invalid targets, blocked commands and exit code alone do not confirm a pass. Share the first counterexample or blocker promptly. Do not silently repeat an invalid label or run a full suite for discovery.",
                    )
                if cfg.get("flow"):
                    routing["available_artifacts"] = [
                        fid
                        for fid, item in materials.get("received_patches", {}).items()
                        if item["file"] and fid in routing.get("permitted", [])
                    ]
                    if "patch_note" in materials:
                        materials["patch_note"] = (
                            "Inspect local patches. To accept one call apply_artifact(finding=F number) on an unchanged or disjoint checkout. Conflicts require manual reconciliation. Recheck resulting behavior."
                        )
                if cfg.get("evidence_arm"):
                    materials["review_targets"] = {
                        fid: dict(tree=tree, author=attachments[fid]["author"])
                        for fid, tree in imported.items()
                        if fid in routing["permitted"]
                    }
                    if materials["review_targets"]:
                        materials["review_guide"] = (
                            "A received tree is available via git show TREE:path in this checkout. For independent checking use public_test(mode=compare, target=exact test, finding=F-number). Runs base and peer in separate copies and reports results to owner. Does not apply it."
                        )
                        if routing.get("four_views"):
                            materials["review_guide"] += (
                                " Discover exact targets with mode=find and the same finding ID. Search only, no test runs."
                            )
                if not cfg.get("verification") and materials.get("review_targets"):
                    materials["review_guide"]="Use git show TREE:path or inspect a separate checkout with terminal. Identify what was actually tested."
                if recovery_notice:
                    materials["last_terminal_recovery"] = recovery_notice
                    recovery_notice = None
                if routing.get("team_review") and materials.get("review_targets"):
                    materials["review_guide"] += (
                        " If public tests miss the behavior, add a new test_*.py inside this repository and compare its exact relative path using the peer finding ID. The same new test runs on both snapshots."
                    )
                if routing.get("delivery_guard") and not routing.get("final_choice") and not cfg.get("verification"):
                    materials["testing_limits"]="Use the terminal and repository tests. Report the actual checkout and limitations."
                if routing.get("delivery_guard") and not routing.get("final_choice") and cfg.get("verification"):
                    materials["testing_limits"] = (
                        "Use public_test(mode=find,target=keyword) to locate tests, then mode=compare "
                        "with an exact TEST path or label. No comparison parameter. Use the public "
                        "launcher directly. A failing old assertion may indicate a regression or a "
                        "conflict with the issue. Compare the baseline and observable behavior, "
                        "report unresolved risks and avoid repeating the same check."
                    )
                    if busy:
                        materials["terminal_state"] = (
                            "BUSY: the last new command did NOT run. Poll with command='' or "
                            "interrupt the old job with command='C-c', is_input=true. Then retry "
                            "only if needed. A new shell command now will be replaced by a poll, "
                            "then Ctrl+C if still stuck. Use an explicit poll to keep waiting. "
                            "You may still edit files, use public_test or finish."
                        )
                request = project_wire(
                    request,
                    routing,
                    materials,
                )
                if not routing["direct"] and cfg.get("verification"):
                    for msg in request["messages"][-2:-1]:
                        msg["content"] = msg["content"].replace(
                            "Share the first counterexample or blocker promptly.",
                            "Record any counterexample or blocker.",
                        )
        elif request.get("tools") and not cfg.get("native_single"):
            request["tools"] = [
                t for t in request["tools"] if t["function"]["name"] != "request_channel"
            ]
        if routing and routing.get("final_choice") and request.get("tools"):
            if deciding:
                raise Boundary()
            deciding = True
        emit(request=request)
        response = json.loads(input())
        if response.get("stop"):
            raise Boundary()
        if (not deciding and not stop_retried and routing and routing.get("pool_run")
            and cfg["member"] == "A" and before != base and request.get("tools")
            and any(tool["function"]["name"] == "finish" for tool in request["tools"])
            and plain_stop(response)):
            # A natural-language ending is never consent. The original is already metered.
            stop_retried = True
            interventions.append("plain_stop_confirmation")
            request["messages"][-1]["content"] += (
                " "
                "The last reply ended without an action. This nonempty checkout has NOT been submitted. "
                "Choose finish(message) to submit it, continue work with a tool, or end without a tool to withhold. "
                "No approval or extra testing is required.")
            emit(request=request)
            retry = json.loads(input())
            if not retry.get("stop"):
                response = retry
            else:
                interventions.append("confirmation_not_admitted")
        if (
            deciding
            and routing.get("pool_run")
            and retry_empty_choice(response, routing["capabilities"])
        ):
            # No action has been executed. The host reserves and charges this request normally.
            interventions.append("final_blank_retry")
            request["messages"][-1]["content"] += (
                " Last response was empty. Select finish or decline once for this same checkout."
            )
            emit(request=request)
            retry = json.loads(input())
            if not retry.get("stop"):
                response = retry
            else:
                interventions.append("final_retry_not_admitted")
        if deciding and routing.get("pool_run") and reconsider_decline(
            response, routing["capabilities"]
        ):
            interventions.append("decline_confirmation")
            request["messages"][-1]["content"] += (
                " You selected decline. This would end WITHOUT submitting the nonempty checkout."
                " No action has executed. Decide once more for this same checkout."
                " To submit despite limitations choose finish(message)."
                " To withhold submission choose decline(reason)."
            )
            emit(request=request)
            retry = json.loads(input())
            if not retry.get("stop"):
                response = retry
            else:
                interventions.append("decline_confirmation_not_admitted")
        current_request = response.get("id")
        if deciding:
            calls = response["choices"][0]["message"].get("tool_calls") or []
            if (
                routing.get("explicit_decline")
                and len(calls) == 1
                and calls[0]["function"]["name"] == "decline"
            ):
                interventions.append("declined")
            if (
                len(calls) != 1
                or calls[0]["function"]["name"] != "finish"
                or not routing["capabilities"]["finish"]
            ):
                interventions.append("final_choice_no_submission")
                raise Boundary()
        if routing and routing.get("delivery_guard") and busy:
            recover_terminal(response, busy, interventions)
            if "terminal_poll" in interventions or "terminal_interrupt" in interventions:
                recovery_notice = (
                    "The requested new command did not run. Only the prior foreground "
                    "job was polled or interrupted. Retry the new command if needed."
                )
                if "terminal_poll" in interventions:
                    busy += 1
        if cfg.get("panel3562"):
            protect_session(response, interventions)
        if cfg.get("core387"):
            capture386.prepare(response)
        elif routing and routing.get("requirements"):
            prepare_scripts(response, adapted, seconds=cfg.get("script_timeout", 120))
        if routing and routing.get("owner_feedback") and request.get("tools"):
            schema = next(
                (
                    tool["function"]["parameters"]
                    for tool in request["tools"]
                    if tool["function"]["name"] == "public_test"
                ),
                None,
            )
            for call in response["choices"][0]["message"].get("tool_calls") or []:
                fn = call["function"]
                if fn["name"] != "public_test" or schema is None:
                    continue
                try:
                    data = json.loads(fn["arguments"])
                except (ValueError, TypeError):
                    data = None
                requested = data.get("timeout") if isinstance(data, dict) else None
                bad = (
                    checked_public(schema, data)
                    if routing.get("work_gap")
                    else public_arguments(schema, data)
                )
                audit = dict(request=response["id"], call=call.get("id"), status="valid")
                if bad:
                    if routing.get("structured"):
                        audit["argument_hash"] = hashlib.sha256(
                            fn["arguments"].encode()
                        ).hexdigest()
                    audit.update(bad)
                    fn["arguments"] = json.dumps(
                        dict(mode="rejected", target="", rejection=json.dumps(bad))
                    )
                else:
                    audit.update(
                        mode=data["mode"],
                        target=data["target"],
                        seconds=int(data.get("timeout", PUBLIC_MAX_SECONDS)),
                    )
                    if "timeout" in data:
                        if routing.get("work_gap"):
                            audit["requested_seconds"] = requested
                        data["timeout"] = int(data["timeout"])
                        fn["arguments"] = json.dumps(data)
                test_audit.append(audit)
        if cfg.get("verification"):
            for c in response["choices"][0]["message"].get("tool_calls") or []:
                fn = c["function"]
                if fn["name"] == "public_test" or (
                    fn["name"] == "terminal"
                    and re.search(r"runtests[.]py|pytest|bin/test", fn["arguments"])
                ):
                    emit(testing=True)
                    break
        if routing and routing.get("evidence_arm"):
            for c in response["choices"][0]["message"].get("tool_calls") or []:
                fn = c["function"]
                if fn["name"] not in ("record_evidence", "assess_finding"):
                    continue
                try:
                    data = json.loads(fn["arguments"])
                except (TypeError, ValueError):
                    data = None
                error = evidence_error(routing, fn["name"], data)
                if error:
                    # Keep original raw requests untouched. Invalid fields must reach the
                    # SDK as a non-mutating rejection rather than a Pydantic exception.
                    if isinstance(data, dict) and data.get("finding") in routing.get(
                        "pending_ids", []
                    ):
                        error["target"] = data["finding"]
                    error["retryable"] &= routing.get("prior_errors", 0) < 1
                    fn["arguments"] = json.dumps(dict(rejection=json.dumps(error)))
        return ModelResponse(**response)

    class ShareAction(Action):
        recipient: str = ""
        message: str
        attach_patch: bool = False
        requirement: str = ""
        version: str = ""
        evidence: str = ""
        alternative: str = ""
        confidence: str = ""
        reply_to: str = ""
        disposition: str = ""
        needs_input: str = ""
        adjustment: str = ""

    class Receipt(Observation):
        pass

    class ApplyAction(Action):
        finding: str

    class ApplyExecutor(ToolExecutor):
        def __call__(self, action, conversation=None):
            fid = action.finding
            if not routing or fid not in routing.get("available_artifacts", []):
                return Receipt.from_text(text="No current authorized attachment for that finding.")
            entry = attachments[fid]
            try:
                result = apply_delivery(base, before, entry, inbox, accepted.get(entry["author"]))
            except (OSError, ValueError, subprocess.CalledProcessError) as err:
                reason = (
                    str(err)
                    if isinstance(err, ValueError)
                    else "patch conflict or unavailable file"
                )
                applied.append(dict(finding=fid, status="rejected", reason=reason))
                return Receipt.from_text(text=reason)
            accepted[entry["author"]] = entry["tree"]
            applied.append(dict(finding=fid, status="applied", digest=entry["digest"], tree=result))
            return Receipt.from_text(
                text="Applied " + fid + " to " + result + ". Not yet verified."
            )

    class ApplyArtifactTool(ToolDefinition[ApplyAction, Receipt]):
        @classmethod
        def create(cls, *args, **kwargs):
            return [
                cls(
                    description="Optionally apply a delivered patch by finding ID. Checks origin, hash and local overlap. Does not overwrite conflicting edits or run tests.",
                    action_type=ApplyAction,
                    observation_type=Receipt,
                    executor=ApplyExecutor(),
                )
            ]

    class EvidenceAction(Action):
        source: int = 0
        expected: str = ""
        observation: str = ""
        hypothesis: str = ""
        uncertainty: str = ""
        counterexample: str = ""
        confidence: str = ""
        finding: str = ""
        decision: str = ""
        changed: bool | None = None
        rejection: str = ""

    class Note(ToolExecutor):
        def __call__(self, action, conversation=None):
            if action.rejection:
                evidence_errors.append(json.loads(action.rejection))
                return Receipt.from_text(text=action.rejection)
            if evidence_notes:
                return Receipt.from_text(text="One record per action. No further change.")
            initial = routing["independent_gate"]
            keys = evidence_contract(routing)["parameters"]["properties"]
            row = {k: getattr(action, k) for k in keys if getattr(action, k) != ""}
            if initial:
                row.setdefault("counterexample", "")
            evidence_notes.append(dict(stage="first" if initial else "followup", **row))
            return Receipt.from_text(
                text="Private checkpoint saved. It does not send a message or change the checkout."
            )

    class RecordEvidenceTool(ToolDefinition[EvidenceAction, Receipt]):
        @classmethod
        def create(cls, *args, **kwargs):
            return [
                cls(
                    description="Private initial assessment.",
                    action_type=EvidenceAction,
                    observation_type=Receipt,
                    executor=Note(),
                )
            ]

    class AssessFindingTool(ToolDefinition[EvidenceAction, Receipt]):
        @classmethod
        def create(cls, *args, **kwargs):
            return [
                cls(
                    description="Optional assessment of a received item.",
                    action_type=EvidenceAction,
                    observation_type=Receipt,
                    executor=Note(),
                )
            ]

    class PublicTestAction(Action):
        requirement: str = ""
        mode: str
        target: str
        finding: str = ""
        timeout: int = PUBLIC_MAX_SECONDS
        rejection: str = ""

    class PublicTestExecutor(ToolExecutor):
        def __call__(self, action, conversation=None):
            if action.rejection:
                return Receipt.from_text(text=action.rejection)
            if not 1 <= action.timeout <= PUBLIC_MAX_SECONDS:
                return Receipt.from_text(
                    text=f"No run. Timeout must be 1 to {PUBLIC_MAX_SECONDS} seconds."
                )
            if snapshot() != before:
                return Receipt.from_text(
                    text="Workspace changed in this step. Call public_test separately."
                )
            tree = before
            names = options()[0]
            if action.finding:
                if (
                    action.mode
                    not in (("compare", "find") if routing.get("four_views") else ("compare",))
                    or action.finding not in imported
                    or action.finding not in routing.get("permitted", [])
                ):
                    return Receipt.from_text(
                        text="No run. Use compare with a delivered review target."
                    )
                tree = imported[action.finding]
                names = test_index(base, tree, cfg["public_tests"], cfg["issue"])[0]
            reuse = bool(routing and routing.get("pool_run"))
            run = bounded_public if reuse else check_public
            record, display = run(
                *([check_cache] if reuse else []),
                cfg["public_tests"],
                base,
                tree,
                action.mode,
                action.target,
                names,
                seconds=action.timeout,
                local_probe_tree=before if routing.get("pool_run") or (routing.get("team_review") and action.finding) else None,
                **({"request": current_request} if reuse else {}),
            )
            if display.get("reused"):
                test_audit.append(
                    dict(
                        request=current_request,
                        mode=action.mode,
                        target=action.target,
                        status="reused",
                        original_request=display["original_request"],
                        checked_tree=tree,
                    )
                )
            if action.finding:
                if record:
                    record.update(finding=action.finding, tree=tree)
                display.update(finding=action.finding, tree=tree, independent_checkout=before)
                if routing.get("four_views") and display.get("executed") is False:
                    display["note"] += (
                        " For peer comparison keep this finding ID and use mode compare. The tree ID is not a test target."
                    )
            if record:
                if action.requirement and action.requirement in routing.get("check_requirements",[]):
                    record["intended_requirement"]=action.requirement
                    display["intended_requirement"]=action.requirement
                public_runs.append(record)
            return Receipt.from_text(text=json.dumps(display, ensure_ascii=False))

    class PublicTestTool(ToolDefinition[PublicTestAction, Receipt]):
        @classmethod
        def create(cls, *args, **kwargs):
            return [
                cls(
                    description="Find or run public repository tests. Use mode compare and one exact suggested target to check the base and your current checkout in separate copies. No shell or pipes. Run on the intended tree. Report differences and limitations with share.",
                    action_type=PublicTestAction,
                    observation_type=Receipt,
                    executor=PublicTestExecutor(),
                )
            ]

    class Share(ToolExecutor):
        def __call__(self, action, conversation=None):
            recipient = target(action.recipient, peers)
            if routing and routing.get("reliable"):
                problem = share_error(
                    routing["capabilities"], recipient, action.reply_to, action.disposition
                )
                if problem or not action.message.strip():
                    return Receipt.from_text(
                        text=problem or "No delivery. Provide a nonempty message."
                    )
            if not recipient:
                return Receipt.from_text(
                    text=f"No delivery. Use a current ID from {peers}."
                    if peers
                    else "No delivery. No active direct recipient."
                )
            if (
                action.reply_to
                and routing
                and "reply_authors" in routing
                and routing["reply_authors"].get(action.reply_to) != recipient
            ):
                allowed = [
                    f for f, author in routing["reply_authors"].items() if author == recipient
                ]
                return Receipt.from_text(
                    text=f"No delivery. reply_to must refer to a finding from {recipient}: {allowed}. For a new message omit reply_to and disposition."
                )
            item = dict(recipient=recipient, message=action.message)
            if routing:
                item["sent_at"] = time.time()
            if action.attach_patch:
                item.update(publication(base))
            else:
                item["tree"] = snapshot()
            item["details"] = {
                key: getattr(action, key)
                for key in (
                    "requirement",
                    "evidence",
                    "alternative",
                    "confidence",
                    "reply_to",
                    "disposition",
                )
                if getattr(action, key)
            }
            if action.adjustment:
                if (
                    not routing
                    or not routing.get("revision_basis")
                    or not 0 < len(action.adjustment.strip()) <= 320
                ):
                    return Receipt.from_text(
                        text="No delivery. Omit adjustment or use a nonempty request of at most 320 characters after an observation."
                    )
                item["details"].update(
                    adjustment=action.adjustment.strip(), basis_event=routing["revision_basis"]
                )
            if cfg.get("panel3562") and action.needs_input:
                if action.needs_input not in ("report", "patch"):
                    return Receipt.from_text(
                        text="No delivery. needs_input must be patch or report, or omitted."
                    )
                item["details"]["needs_input"] = action.needs_input
            if action.version:
                item["details"]["claimed_version"] = action.version
            if routing and item.get("patch"):
                sent.add((recipient, item["digest"]))
            outbox.append(item)
            return Receipt.from_text(
                text="Queued for "
                + recipient
                + (". Patch " + item["digest"] if action.attach_patch else "")
            )

    class ShareTool(ToolDefinition[ShareAction, Receipt]):
        @classmethod
        def create(cls, *args, **kwargs):
            return [
                cls(
                    description="Send a finding or hypothesis in message. Optional evidence should cite observed facts and the tested version. For a reply use reply_to (finding ID) and disposition (checked, adopted or rejected). Set attach_patch=true to include a snapshot of your changes from the original repository. Later edits stay private.",
                    action_type=ShareAction,
                    observation_type=Receipt,
                    executor=Share(),
                )
            ]

    class ConnectAction(Action):
        recipient: str

    class Connect(ToolExecutor):
        def __call__(self, action, conversation=None):
            if not routing or action.recipient not in routing["requestable"]:
                return Receipt.from_text(text="No request. Check current active peers.")
            links.append(action.recipient)
            return Receipt.from_text(
                text="Channel request sent to OSA. No message sent. Continue working."
            )

    class RequestChannelTool(ToolDefinition[ConnectAction, Receipt]):
        @classmethod
        def create(cls, *args, **kwargs):
            return [
                cls(
                    description="Ask OSA for an outgoing channel to an active member without a direct route. No content is delivered.",
                    action_type=ConnectAction,
                    observation_type=Receipt,
                    executor=Connect(),
                )
            ]

    class Member(Agent):
        @property
        def prompt_dir(self):
            return str(Path(sys.modules[Agent.__module__].__file__).parent / "prompts")

        def step(self, conversation, **kwargs):
            super().step(conversation, **kwargs)
            conversation.pause()  # At a completed SDK step, never during a tool call.

    # The SDK restores tool descriptors by global class name in the isolated interpreter.
    for cls in (
        EvidenceAction,
        RecordEvidenceTool,
        AssessFindingTool,
        ApplyAction,
        ApplyArtifactTool,
        PublicTestAction,
        PublicTestTool,
        ShareAction,
        Receipt,
        ShareTool,
        ConnectAction,
        RequestChannelTool,
        Member,
    ):
        cls.__qualname__ = cls.__name__
        globals()[cls.__name__] = cls
    os.environ.setdefault("GIT_PAGER", "cat")
    sdk_llm.litellm_completion = complete
    llm = LLM(
        model="openai/" + cfg["model"],
        api_key="isolated",
        num_retries=0,
        max_input_tokens=98304,
        max_output_tokens=32768,
    )
    tools = get_default_tools(enable_browser=False, enable_sub_agents=False)
    if cfg["team"]:
        if cfg.get("verification"):
            register_tool("public_test", PublicTestTool.create()[0])
            tools.append(Tool(name="public_test"))
        if cfg.get("flow") and cfg.get("team"):
            register_tool("apply_artifact", ApplyArtifactTool.create()[0])
            tools.append(Tool(name="apply_artifact"))
        if cfg.get("evidence_arm"):
            register_tool("record_evidence", RecordEvidenceTool.create()[0])
            tools.append(Tool(name="record_evidence"))
            register_tool("assess_finding", AssessFindingTool.create()[0])
            tools.append(Tool(name="assess_finding"))
        register_tool("share", ShareTool.create()[0])
        tools.append(Tool(name="share"))
        register_tool("request_channel", RequestChannelTool.create()[0])
        tools.append(Tool(name="request_channel"))
    agent_cls = Agent if cfg.get("native_single") or cfg.get("panel3562") == "A0" else Member
    agent = agent_cls(llm=llm, tools=tools, condenser=get_default_condenser(llm))

    def record(event):
        nonlocal busy
        if capture386 is not None:
            capture386.record(event)
        obs = getattr(event, "observation", None)
        if obs is not None:
            if cfg.get("panel3562") == "A0" and event.tool_name != "finish":
                session.pause()
            if capture and event.tool_name in ("terminal", "file_editor"):
                text = getattr(obs, "text", "") or getattr(obs, "output", "")
                observations.append(
                    dict(
                        tool=event.tool_name,
                        output=str(text)[:3000],
                        error=bool(getattr(obs,"is_error",False)),
                        terminal_busy="is NOT executed. The previous command is still running"
                        in str(getattr(getattr(obs, "metadata", None), "suffix", ""))
                        if event.tool_name == "terminal"
                        else False,
                        output_tail=str(text)[-3000:] if event.tool_name == "terminal" else "",
                        exit_code=getattr(obs, "exit_code", None),
                    )
                )
            if event.tool_name == "terminal" and routing and routing.get("delivery_guard"):
                suffix = str(getattr(getattr(obs, "metadata", None), "suffix", ""))
                if "is NOT executed. The previous command is still running" in suffix:
                    busy += 1
                elif getattr(obs, "exit_code", None) not in (None, -1):
                    busy = 0
                elif busy and "No previous running command" in str(getattr(obs, "text", "")):
                    busy = 0
            actions.append(dict(tool=event.tool_name, exit_code=getattr(obs, "exit_code", None)))
        if getattr(event, "tool_name", None) == "finish":
            message = getattr(getattr(event, "action", None), "message", None)
            if message is not None:
                notes.append(message)

    routing = None
    sent = set()
    links = []
    capture = False
    observations = []
    session = Conversation(agent=agent, workspace=str(REPO), visualizer=None, callbacks=[record])
    inbox = Path(tempfile.mkdtemp(prefix="pws-share-"))
    attachments = {}
    accepted = {}
    actions, notes, outbox, adapted, applied = [], [], [], [], []
    fresh = True
    interventions = []
    emit(ready=base)
    try:
        for line in sys.stdin:
            turn = json.loads(line)
            if turn.get("export"):
                emit(candidate=publication(base))
                return
            if turn.get("save_point"):
                if fresh and turn.get("prime_issue"):
                    session.send_message(cfg["issue"])
                    fresh = False
                emit(
                    state=dict(
                        candidate=publication(base),
                        member=cfg["member"],
                        base=base,
                        events=[e.model_dump(mode="json") for e in session.state.events],
                        knowledge=session.state.activated_knowledge_skills,
                        agent_state=session.state.agent_state,
                        sent=sorted(sent),
                        check_cache=check_cache,
                        **({"stop_retried": True} if stop_retried else {}),
                        inbox=str(inbox),
                        attachments=attachments,
                        accepted=accepted,
                        files={
                            p.name: base64.b64encode(p.read_bytes()).decode()
                            for p in inbox.glob("*.patch")
                            if p.is_file()
                            and not p.is_symlink()
                            and p.stat().st_size < 16 * 1024**2
                        },
                    )
                )
                continue
            if turn.get("restore"):
                from openhands.sdk.event.base import Event

                state = turn["restore"]
                stop_retried = state.get("stop_retried",False)
                check_cache.update(state.get("check_cache", {}))
                if not fresh or state["member"] != cfg["member"] or state["base"] != base:
                    raise ValueError("Invalid restore destination")
                candidate = state["candidate"]
                raw = base64.b64decode(candidate["patch"], validate=True)
                if hashlib.sha256(raw).hexdigest() != candidate["digest"]:
                    raise ValueError("Invalid saved patch")
                if raw:
                    subprocess.run(
                        ["git", "apply", "--binary", "-"], cwd=REPO, input=raw, check=True
                    )
                for prior in state.get("prior_candidates", []):
                    import_candidate(
                        base,
                        prior["tree"],
                        prior["digest"],
                        base64.b64decode(prior["patch"], validate=True),
                    )
                if snapshot() != candidate["tree"]:
                    raise ValueError("Cannot reconstruct frozen tree")
                if not re.fullmatch(r"/tmp/pws-share-[a-z0-9_]+", state["inbox"]):
                    raise ValueError("Invalid inbox")
                inbox = Path(state["inbox"])
                inbox.mkdir(mode=0o700)
                for name, blob in state["files"].items():
                    data = base64.b64decode(blob, validate=True)
                    if name != hashlib.sha256(data).hexdigest() + ".patch":
                        raise ValueError("Invalid archived snapshot")
                    (inbox / name).write_bytes(data)
                attachments.update(state.get("attachments", {}))
                if cfg.get("evidence_arm"):
                    for fid, entry in attachments.items():
                        path = inbox / (entry["digest"] + ".patch")
                        if path.exists():
                            imported[fid] = import_candidate(
                                base, entry["tree"], entry["digest"], path.read_bytes()
                            )
                # Past artifact trees may not exist in the new Git object store.
                for author, tree in state.get("accepted", {}).items():
                    if tree != candidate["tree"] and not any(
                        entry.get("author")==author and imported.get(fid)==tree
                        for fid,entry in attachments.items()
                    ):
                        raise ValueError("Saved applied snapshot unavailable for its author")
                    accepted[author] = tree

                for event in state["events"]:
                    session.state.events.append(Event.model_validate(event))
                session.state.rebuild_view()
                session.state.activated_knowledge_skills = state["knowledge"]
                session.state.agent_state = state["agent_state"]
                sent.update(map(tuple, state["sent"]))
                fresh = False
                emit(restored=candidate["tree"], events=len(state["events"]))
                continue
            if cfg.get("native_single"):
                if not fresh or turn != {"run_native": True} or cfg["team"] or cfg["flow"]:
                    raise ValueError("native session only accepts the original issue")
                session.send_message(cfg["issue"])
                fresh = False
                try:
                    session.run()
                    status = session.state.execution_status.value
                except Boundary:
                    status = "budget"
                emit(status=status, actions=actions, explicit_finish=bool(notes))
                continue
            if fresh:
                session.send_message(cfg["issue"])
                fresh = False
            capture = turn.get("capture", False)
            observations.clear()
            if capture386 is not None:
                capture386.done.clear()
            public_runs.clear()
            test_audit.clear()
            evidence_notes.clear()
            evidence_errors.clear()
            routing = turn.get("routing")
            links.clear()
            peers = turn["peers"]
            if routing:
                assert routing["direct"] == peers
                attachments.update(routing.get("received_patches", {}))
            applied.clear()
            actions.clear()
            adapted.clear()
            interventions.clear()
            notes.clear()
            outbox.clear()
            if turn.get("notice"):
                session.send_message(turn["notice"])
            if turn.get("private_note"):
                session.send_message(
                    "Your own provisional starting note, not a peer finding. Reconsider against actual evidence. "
                    + json.dumps(turn["private_note"], ensure_ascii=False)
                )
            for msg in turn["mail"]:
                text = msg["message"]
                if routing:
                    text += f"\nSent from {msg['workspace']} under organization {msg['organization_version']}. Sender tree at publication only. Check the tested version."
                if msg.get("details"):
                    text += "\n" + json.dumps(msg["details"], ensure_ascii=False)
                if msg.get("patch"):
                    raw = base64.b64decode(msg["patch"], validate=True)
                    digest = hashlib.sha256(raw).hexdigest()
                    if digest != msg["digest"]:
                        raise ValueError("Damaged peer patch")
                    path = inbox / (digest + ".patch")
                    if not path.exists():
                        path.write_bytes(raw)
                    if path.is_symlink() or path.read_bytes() != raw:
                        raise ValueError("Modified peer patch")
                    attachments[msg["id"]] = dict(
                        tree=msg["tree"], author=msg["author"], digest=digest
                    )
                    if cfg.get("evidence_arm"):
                        try:
                            imported[msg["id"]] = import_candidate(base, msg["tree"], digest, raw)
                        except (subprocess.SubprocessError, ValueError, OSError):
                            text += " Peer snapshot unavailable. Do not claim version verification."
                    text += f"\nLocal patch {path} for tree {msg['tree']}. Check the current workspace before applying."
                session.send_message(
                    f"[Finding {msg['id']} from {msg['author']}, source tree {msg.get('tree')}] Peer claim, check before use. "
                    + text
                )
            before = snapshot()
            try:
                session.run()
                status = session.state.execution_status.value
            except Boundary:
                status = ("declined" if "declined" in interventions else
                          "no_submission" if "final_choice_no_submission" in interventions else "budget")
            after = snapshot()
            if cfg.get("core387") and capture386.done:
                for _ in range(4):
                    time.sleep(.08)
                    current=snapshot()
                    if after==current:
                        break
                    after=current
                else:
                    raise ValueError("unstable workspace after terminal action")
                if any(row.get("confirmed_exit") is False and row["exit_code"] not in (None,-1) and "is NOT executed" not in row["pty"] for row in capture386.done):
                    raise ValueError("missing or inconsistent terminal exit marker")
            if cfg.get("flow"):
                dest = routing.get("finish_to")
                if status == "finished" and dest and dest in peers and notes:
                    outbox.append(
                        dict(
                            recipient=dest,
                            message=notes[-1],
                            tree=after,
                            mode="automatic_finish",
                            sent_at=time.time(),
                        )
                    )
            elif status == "finished" and cfg["team"] and turn["integrator"] != cfg["member"]:
                item = publication(base)
                if routing:
                    # Returning an unchanged attachment to its author is not a contribution.
                    original = {(a["author"], a["digest"]) for a in attachments.values()}
                    item = finish_item(item, turn["integrator"], sent | original)
                    item["sent_at"] = time.time()
                if not any(
                    "digest" in item
                    and m.get("digest") == item["digest"]
                    and m["recipient"] == turn["integrator"]
                    for m in outbox
                ):
                    outbox.append(
                        dict(
                            recipient=turn["integrator"],
                            mode="automatic_finish",
                            message=notes[-1] if notes else "Finished.",
                            **item,
                        )
                    )
            emit(
                status=status,
                before=before,
                after=after,
                actions=actions,
                script_commands=adapted,
                finish_seen=bool(notes),
                interventions=interventions,
                applications=applied,
                initial_observation=observations,
                commands386=capture386.done if capture386 is not None else [],
                public_runs=public_runs,
                public_test_audit=test_audit,
                evidence_notes=evidence_notes,
                evidence_errors=evidence_errors,
                imported={
                    x["id"]: imported.get(x["id"])
                    for x in turn["mail"]
                    if x.get("patch") and cfg.get("evidence_arm")
                },
                outbox=outbox,
                received=[x["id"] for x in turn["mail"]],
                channel_requests=links,
            )
    finally:
        session.close()


if __name__ == "__main__":
    main()
