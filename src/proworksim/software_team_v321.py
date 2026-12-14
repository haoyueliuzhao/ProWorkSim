"""Bounded worker guidance and explicit, version-bound whole-file overwrite protection."""

import ast
from copy import deepcopy
import json
from types import SimpleNamespace

from . import software_team_v316 as base
from .software_context_builder_v230 import compact, identity, object_text
from .software_candidate_finish import PROJECT

Strategy = base.Strategy
mid = base.mid
LOOKUPS = {"read_file", "list_files", "search_file", "search_repository"}
EDIT_HINT = (
    "Use replace_file(path,old,new) for a unique local change. write_file replaces the ENTIRE existing file. "
    "Never use a snippet, a diff or a page as a full file. Use create_file for a new path."
)
FINISH = (
    "Only member_001 can finish. submit_integration({}) saves its current tree and ends the task. "
    "Tests, package closure, publication and peer approval do not gate submission."
)


def syntax_error(text):
    try:
        ast.parse(text)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return f"{getattr(exc, 'msg', type(exc).__name__)} at line {getattr(exc, 'lineno', '?')}"
    return None


def hazards(path, old, text, page_ends=()):
    reasons = []
    if len(old.splitlines()) >= 40 and (
        len(text) * 2 < len(old) or len(text.splitlines()) * 2 < len(old.splitlines())
    ):
        reasons.append("more than half the lines or characters would disappear")
    if any(text.rstrip().endswith(end) for end in page_ends if end):
        reasons.append("ends at an incomplete page boundary")
    if path.endswith(".py") and (err := syntax_error(text)) and not syntax_error(old):
        reasons.append("new Python syntax error: " + err)
    return reasons


def token(actor, ref, path, old, text):
    return identity([actor, ref, path, old, text])[:16]


def descriptions(rows, dynamic):
    rows = deepcopy(rows)
    for row in rows:
        fn = row.get("function", row)
        if fn["name"] == "write_file":
            fn["description"] = (
                EDIT_HINT
                + " For an intentional risky rewrite only, resend the identical proposal with confirm_overwrite from its warning."
            )
            fn["parameters"]["properties"]["confirm_overwrite"] = dict(
                type="string",
                description="Optional exact confirmation from this version's overwrite warning. Normally omit.",
            )
        if fn["name"] == "send_message":
            if not dynamic:
                fn["description"] = (
                    "Fixed team. Use an available outgoing task_id from message_routes. No OSA can grant a missing route. Use root_goal for a general note. Only message_sequence proves delivery."
                )
            else:
                fn["description"] = (
                    "Prefer message_routes for immediate delivery. A pending request is NOT delivery. "
                    + fn["description"]
                )
    return rows


def routes(w, actor, peer=None):
    peers = w.available_workers() - {actor}
    return {
        p: [t for t in sorted(w.dynamic()["work"]) if w._work_link(t, actor, p)]
        for p in sorted(peers)
        if peer is None or p == peer
    }


class World(base.World):
    def _tool_definitions(self, project_id):
        rows = super()._tool_definitions(project_id)
        return descriptions(rows, self.has_osa) if project_id == PROJECT else rows

    def _request_link(self, actor, tool, args):
        peer = args.get("recipient", args.get("to_member"))
        paths = routes(self, actor, peer).get(peer, [])
        guidance = f"Available task IDs to {peer}: {paths}. Use task_id=root_goal for a general message. A message never transfers a patch."
        if not self.has_osa:
            self.org_reject(
                "Not delivered. No channel approval in this fixed team. " + guidance,
                "fixed_route_unavailable",
                recipient=peer,
                available_task_ids=paths,
            )
        result = super()._request_link(actor, tool, args)
        if result.get("delivered") is False:
            result["next_action"] = guidance + " " + result.get("next_action", "")
        return result

    def _action_write_file(self, actor, project_id, path, text):
        # All ordinary schema and workspace/role checks still run on the inherited dispatch.
        art, version, bundle = self._bundle(actor, write=True)
        self._writable(path)
        old = self._text_entry(bundle, path)
        ref = dict(object_id=art["artifact_id"], version_id=version)
        key = token(actor, ref, path, old, text)
        reasons = hazards(path, old, text, self.pages.get((actor, identity(ref)), []))
        if self.confirmation is not None and self.confirmation != key:
            self.org_reject(
                "Stale or mismatched confirmation. Read the current file and retry without confirmation.",
                "stale_overwrite",
            )
        if reasons and self.confirmation != key:
            self.org_reject(
                f"No edit. {path} would change from {len(old.splitlines())} to {len(text.splitlines())} lines: "
                + ", ".join(reasons)
                + ". "
                + EDIT_HINT
                + f" Re-read the intact file. Only if intentional repeat identical text with confirm_overwrite={key}.",
                "whole_file_risk",
                source_reference=ref,
                confirm_overwrite=key,
            )
        return self._write_file(actor, path, text, art, version, bundle)

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if project_id != PROJECT:
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        if (
            tool == "send_message"
            and not self.has_osa
            and arguments.get("recipient") == "organization_strategy"
        ):
            self.org_reject(
                "This team has no OSA. Select a live peer and use the available message_routes.",
                "fixed_team_no_osa",
            )
        if tool == "write_file":
            arguments = dict(arguments)
            self.confirmation = arguments.pop("confirm_overwrite", None)
        try:
            res = super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        finally:
            if tool == "write_file":
                self.confirmation = None
        if not isinstance(res, dict):
            return res
        ref = res.get("source_reference")
        if ref and tool in ("diff_workspace", "read_file") and res.get("next_cursor"):
            tail = res.get("text", "").rstrip().splitlines()
            if tail and len(tail[-1].strip()) >= 8:
                ends = self.pages.setdefault((actor, identity(ref)), [])
                ends.append(tail[-1].lstrip("+-")[-64:])
                del ends[:-16]
            res["partial_view"] = "More content exists. This page is not a replacement file."
        if ref and tool in LOOKUPS:
            seen = self.queries.setdefault(actor, {})
            stamp = identity([ref, tool, arguments])
            count = seen[stamp] = seen.get(stamp, 0) + 1
            if count > 1:
                res["repeated_lookup"] = dict(
                    count=count,
                    source=ref,
                    matches=res.get("total_matches"),
                    advice="Same arguments and source. Use the previous evidence, advance the cursor or change the search. Search text is literal.",
                )
                self.last_repeat[actor] = res["repeated_lookup"]
            else:
                self.last_repeat.pop(actor, None)
        else:
            self.last_repeat.pop(actor, None)
        return res


def clean_fields(value):
    # Only filter known observation structures. Never rewrite issue text or file contents.
    if not isinstance(value, dict):
        return
    for field in (
        "delivery_gap",
        "final_steps_after_package_chain",
        "final_fix_test_submit_still_explicit",
        "fix_patch_arguments",
        "delivery_contract",
        "package_chain",
    ):
        value.pop(field, None)
    for field in (
        "observation",
        "observation_delta",
        "changed",
        "result",
        "delivery_status",
        "delivery_readiness",
        "submission",
    ):
        clean_fields(value.get(field))


def revise(shown, actor, w):
    msgs = shown["messages"]
    for m in msgs[1:-1]:
        if m["role"] not in ("user", "tool"):
            continue
        prefix = "Historical tool receipt. Current assignment is in organization_context.\n"
        text = m.get("content")
        if not isinstance(text, str):
            continue
        obj = object_text(text.removeprefix(prefix))
        if not isinstance(obj, dict):
            continue
        clean_fields(obj)
        if "finish_rule" in obj:
            obj["finish_rule"] = FINISH
        m["content"] = (prefix if text.startswith(prefix) else "") + compact(obj)
    card = json.loads(msgs[-1]["content"])
    ctx = card["decision_context"]
    if actor in w.last_repeat:
        ctx["repeat"] = w.last_repeat[actor]
    ctx["message_routes"] = routes(w, actor)
    ctx["route_rule"] = (
        "Keys are recipients; values are available task IDs. For general messages use root_goal. Only message_sequence confirms delivery."
    )
    if not w.has_osa:
        ctx["route_rule"] += " Fixed team, no OSA approval."
    if actor == base.SIGNER:
        info = w.candidate_summary(actor)
        paths = info["changed_paths"]
        ctx["current_delivery"] = dict(
            version=info["source_reference"],
            changed_paths=paths[:12],
            changed_count=len(paths),
            rule=FINISH,
        )
        if ctx["budget"]["submission_decision"]:
            ctx["next_choice"] = (
                "Last opportunities. Submit the best current candidate now with submit_integration({}) unless addressing a specific outstanding issue. Do not repeat lookups."
                if paths
                else "No changes to submit yet. Prioritize the smallest justified edit and leave a signing turn."
            )
    else:
        ctx["next_choice"] = (
            "Send new evidence through a listed route. If your duty is complete, yield instead of repeating checks."
        )
    msgs[-1]["content"] = compact(card)
    shown["tools"] = descriptions(shown["tools"], w.has_osa)


def workflow(strategy, spec, arm, limit):
    stack = base.workflow(strategy, spec, arm, limit)
    parent = base.last.SoloProfile if arm == "S" else base.last.TeamProfile

    class Profile(parent):
        def wire_tools(self):
            return descriptions(super().wire_tools(), strategy.organize)

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        w.__class__ = World
        w.has_osa = strategy.organize
        w.pages, w.queries, w.last_repeat, w.confirmation = {}, {}, {}, None
        owner.membership_profile = Profile(True)
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            revise(shown, actor, w)
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(shown["messages"][i])
            meta.update(shown_wire=identity(shown), context_version="v321")
        return shown, meta

    class Execution(stack.Execution):
        __init__ = base.clone_function(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "install": install, "view": view, "Execution": Execution}
    )
