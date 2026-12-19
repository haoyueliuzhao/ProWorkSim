"""Version selection in a member's own workspace. Never consult the official grade."""

from copy import deepcopy
from difflib import unified_diff
from pathlib import PurePosixPath

from .software_graph_execution_v230 import CALL_BOUND

from .software_public_regressions import is_test_module
from .software_context_builder_v230 import identity
from . import software_work_scope as scope
from .software_peer_integrity import markers
from .storage import digest, json_bytes

RECOVER = "recover_candidate"
RESOLVE = "resolve_conflict"


def test_asset(path):
    p = PurePosixPath(path)
    return (
        is_test_module(path)
        or p.name == "conftest.py"
        or bool({"test", "tests"} & set(p.parts[:-1]))
        or p.name.endswith(("_test.py", "_tests.py"))
    )


def differs(a, b, path):
    return any(a[k].get(path) != b[k].get(path) for k in ("files", "entry_metadata"))


def test_basis(tree, baseline, selected):
    """Conservative fingerprint of changed suite assets, including deleted tests and fixtures."""
    paths = set(tree["files"]) | set(baseline["files"])
    selected = set(selected or ())
    changes = [p for p in paths if differs(tree, baseline, p) and (p in selected or test_asset(p))]
    return identity(
        [(p, tree["files"].get(p), tree["entry_metadata"].get(p)) for p in sorted(changes)]
    )


def record(w, actor, after, paths, result):
    base = w._bundle(actor, baseline=True)[2]
    history = w.audit_state().setdefault("candidate_history", {}).setdefault(actor, [])
    touched = set(history[-1]["changed"]) if history else set()
    for p in paths:
        if differs(after, base, p):
            touched.add(p)
        else:
            touched.discard(p)
    product = any(not test_asset(p) for p in touched)
    kind = "non_test_changes" if product else "test_only" if touched else "unchanged"
    history.append(
        dict(
            source=result["source_reference"].copy(),
            operation=result["operation"],
            changed=sorted(touched),
            kind=kind,
            included=list(after["included_patch_ids"]),
            files=result["files_sha256"],
            metadata=result["entry_metadata_sha256"],
        )
    )


def history(w, actor):
    return w.audit_state().get("candidate_history", {}).get(actor, [])


def checks(w, actor):
    by_version = {}
    for t in w.audit_state()["tests"].values():
        r = t["source_reference"]
        if t["worker_id"] != actor or not (t.get("executed_case_count") or 0):
            continue
        if t["execution_status"] in ("PASSED", "FAILED"):
            by_version.setdefault((r["object_id"], r["version_id"]), []).append(
                dict(sequence=t["test_sequence"], result=t["execution_status"])
            )
    return by_version


def inventory(w, actor, editable):
    """Only the owner sees local checkpoints. Return a bounded view, not file contents."""
    items = history(w, actor)
    if not items:
        return {}
    latest = items[-1]
    ref = latest["source"]
    tests = checks(w, actor)
    previous = []
    matching = []
    for old in reversed(items[:-1]):
        src = old["source"]
        vid = src["version_id"]
        if src["object_id"] != ref["object_id"]:
            continue
        runs = tests.get((src["object_id"], vid), [])
        if (old["files"], old["metadata"]) == (latest["files"], latest["metadata"]):
            if runs and len(matching) < 2:
                matching.append(dict(version=vid, checks=runs[-2:]))
            continue
        if old["included"] != latest["included"] or old["kind"] == "unchanged":
            continue
        previous.append(
            dict(version=vid, kind=old["kind"], checks=runs[-2:], changed=old["changed"][:4])
        )
    # Recent alternatives plus the last tested passing and failing versions.
    retained = previous[:2]
    for status in ("PASSED", "FAILED"):
        extra = next((p for p in previous if any(c["result"] == status for c in p["checks"])), None)
        if extra and extra not in retained:
            retained.append(extra)
    undo = None
    if latest["operation"] == "integrate":
        e = next(
            e
            for e in reversed(w.state["software_events"])
            if e["kind"] == "edit" and e["source_reference"] == ref
        )
        undo = e["previous_reference"]["version_id"]
    return dict(
        current=ref["version_id"],
        operation=latest["operation"],
        kind=latest["kind"],
        current_checks=tests.get((ref["object_id"], ref["version_id"]), [])[-2:],
        alternatives=retained,
        same_content_checks=matching,
        undo_merge=undo,
        editable=bool(editable),
        note="Own history only. Compare before restoring. Recheck after restore. A prior pass is not current validation.",
    )


def difference(before, after):
    return sorted(
        p for p in before["files"].keys() | after["files"].keys() if differs(before, after, p)
    )


def delta(before, after, paths):
    parts = []
    for path in paths[:5]:
        a = before["files"].get(path, "")
        b = after["files"].get(path, "")
        if max(len(a), len(b)) > 100000 or any(
            t["entry_metadata"].get(path, {}).get("encoding", "utf-8") != "utf-8"
            for t in (before, after)
        ):
            parts.append(f"{path}: contents omitted")
            continue
        # Avoid quadratic matching for repetitive files.
        if a.count("\n") + b.count("\n") > 5000:
            parts.append(f"{path}: contents omitted")
            continue
        parts.append(
            "\n".join(
                unified_diff(
                    a.splitlines(),
                    b.splitlines(),
                    "current/" + path,
                    "prior/" + path,
                    lineterm="",
                    n=2,
                )
            )
        )
    return "\n".join(parts)[:3600]


def own(w, actor, current):
    obj, ver, bundle = w._bundle(actor, write=True)
    if ver != current:
        w.org_reject("Workspace changed. Select the current version.", "stale_candidate")
    return obj, ver, bundle


def recover(w, actor, current, version, mode):
    obj, ver, before = own(w, actor, current)
    ref = dict(object_id=obj["artifact_id"], version_id=ver)
    edits = [
        e
        for e in w.state["software_events"]
        if e["kind"] == "edit"
        and e["actor_id"] == actor
        and e["source_reference"]["object_id"] == ref["object_id"]
    ]
    if not edits or edits[-1]["source_reference"] != ref or version == ver:
        w.org_reject("Select an earlier version of your workspace.", "unknown_candidate")
    latest = edits[-1]
    target = dict(ref, version_id=version)
    undo = latest["operation"] == "integrate" and latest["previous_reference"] == target
    saved = next((e for e in edits if e["source_reference"] == target), None)
    if not (undo or saved):
        w.org_reject("No such private checkpoint.", "unknown_candidate")
    after = w._bundle(actor, reference=target)[2]
    expected = latest["before_sha256"] if undo else saved["after_sha256"]
    if digest(json_bytes(after)) != expected:
        raise ValueError("Historical version digest mismatch")
    paths = difference(before, after)
    if mode == "compare":
        return dict(
            current=ver,
            version=version,
            paths=paths[:16],
            count=len(paths),
            preview=delta(before, after, paths),
            preview_only=True,
            undo_merge=undo,
        )
    task = None
    if mode == "undo_merge":
        if not undo:
            w.org_reject("Only the immediate parent of your last merge can be restored.", "not_conflict_parent")
    elif mode == "restore":
        if before["included_patch_ids"] != after["included_patch_ids"] or w._conflicts(actor):
            w.org_reject(
                "Resolve conflicts first. Restoring cannot rewrite integration history.",
                "candidate_lineage_changed",
            )
        choices = w._editable_packages(actor)
        task = w.dynamic()["active_work"].get(actor) or (choices[0] if len(choices) == 1 else None)
        if task not in choices:
            w.org_reject("Select an editable package.", "dynamic_work_context_required")
        for path in paths:
            w._writable(path)
            scope.check_edit(w, actor, "write_file", dict(path=path))
            if markers(after["files"].get(path, "")) - markers(before["files"].get(path, "")):
                w.org_reject("Do not restore conflict markers.", "unresolved_integration_conflict")
    else:
        w.org_reject("Unknown recovery mode.", "invalid_recovery")
    if not paths:
        w.org_reject("That version has the same content.", "unchanged_workspace_edit")
    if task and not w.dynamic()["active_work"].get(actor):
        w._action_begin_work(actor, scope.PROJECT, task)
    result = w._save_edit(actor, obj, ver, before, deepcopy(after), operation=mode, paths=paths)
    if task:
        authors = w.dynamic()["work"][task]["authors"]
        if actor not in authors:
            authors.append(actor)
        w._event_dynamic(
            actor,
            "work_performed",
            task_id=task,
            tool=RECOVER,
            source_reference=result["source_reference"],
        )
    result.update(restored_from=target, requires_fresh_check=True)
    return result


def resolve_text(text, side):
    """Choose only diff3 conflicts. Never accept arbitrary bytes or change other lines."""
    if side not in ("local", "incoming"):
        raise ValueError("Unknown side")
    tags = ["<<<<<<< working-copy", "||||||| frozen-base", "=======", ">>>>>>> incoming-patch"]
    out = []
    phase = 0
    blocks = 0
    for line in text.splitlines(keepends=True):
        token = line.rstrip("\r\n")
        if token == tags[phase]:
            phase = (phase + 1) % 4
            if phase == 0:
                blocks += 1
        elif token in tags and (phase or token != tags[2]):
            raise ValueError("Ambiguous merge markers")
        elif not phase or phase == (1 if side == "local" else 3):
            out.append(line)
    if phase or not blocks:
        raise ValueError("Incomplete merge markers")
    return "".join(out)


def resolve(w, actor, current, path, side):
    obj, ver, before = own(w, actor, current)
    if path not in w._conflicts(actor):
        w.org_reject(
            "Only a recorded conflict on your current workspace may be resolved.",
            "not_recorded_conflict",
        )
    w._writable(path)
    try:
        text = resolve_text(before["files"][path], side)
    except ValueError as err:
        w.org_reject(
            str(err) + ". Undo the merge or use an authorized editor.", "invalid_conflict_markers"
        )
    after = deepcopy(before)
    after["files"][path] = text
    result = w._save_edit(actor, obj, ver, before, after, operation="resolve_" + side, paths=[path])
    result.update(conflicts=w._conflicts(actor), requires_fresh_check=True)
    return result


def share_state(w, actor):
    """Only a coarse public flag, never paths, private contents or private history."""
    items = history(w, actor)
    if not items:
        return dict(version="v1", kind="unchanged", state="unchanged")
    latest = items[-1]
    ref = latest["source"]
    published = next(
        (
            pid
            for pid, p in w._software()["patches"].items()
            if p["author"] == actor and p["source_reference"] == ref
        ),
        None,
    )
    state = (
        "unchanged"
        if latest["kind"] == "unchanged"
        else "published"
        if published
        else "unpublished"
    )
    if not published and latest["operation"] == "integrate" and state != "unchanged":
        state = "integrated"
    return dict(version=ref["version_id"], kind=latest["kind"], state=state)


def release_prompt(ctx, history, names):
    budget = ctx.get("budget") or {}
    if (
        history.get("kind") == "non_test_changes"
        and history.get("operation") != "integrate"
        and not ctx.get("conflicts")
        and "fix_patch" in names
        and "submit_integration" not in names
        and not ctx.get("current_publications")
        and budget.get("team_before_current_request", 5 * CALL_BOUND) <= 4 * CALL_BOUND
    ):
        ctx["next_choice"] = (
            "Your current version is private. To let the signer inspect it before time runs out, use fix_patch(message) now. Mention any risks. This is not submission."
        )


def unpublished(w, actor):
    row = share_state(w, actor)
    return (
        row["state"] == "unpublished"
        and row["kind"] == "non_test_changes"
        and not w._conflicts(actor)
    )


def team_status(w, active, signer):
    """Keep unresolved signer conflicts visible after the merge event has passed."""
    rows = {a: share_state(w, a) for a in sorted(active)}
    conflicts = w._conflicts(signer)
    state = w.org_current_identity(signer)
    tests = [
        t
        for t in w.audit_state()["tests"].values()
        if t["worker_id"] == signer
        and t["source_reference"] == state["source_reference"]
        and t.get("executed_case_count")
    ]
    versions = history(w, signer)
    incoming = []
    if versions:
        changed = set(versions[-1]["changed"])
        included = set(versions[-1]["included"])
        for pid, p in w._software()["patches"].items():
            if (
                pid not in included
                and p["author"] != signer
                and changed.intersection(p["changed_paths"])
            ):
                incoming.append(pid)
    return dict(
        signer=signer,
        signer_source=state["source_reference"],
        overlapping_publications=incoming[-6:],
        conflict_actions=["resolve_conflict"] if conflicts else [],
        can_undo_last_merge=bool(versions and versions[-1]["operation"] == "integrate"),
        signer_conflicts=conflicts[:10],
        conflict_count=len(conflicts),
        signer_exact_checks=[
            dict(sequence=t["test_sequence"], status=t["execution_status"]) for t in tests[-3:]
        ],
        members=rows,
        rule="Private status only. Non-test changes may include scripts. An initial-tree check is baseline evidence. Only the author can release a draft. A conflict persists until resolved.",
    )


def annotate_menu(body, team):
    for choice in body.get("choices", {}).values():
        for t in choice.get("verification_targets", []):
            ref = team["signer_source"]
            version = t.get("target")
            t["purpose"] = (
                "baseline_only"
                if str(version).endswith("/v1")
                else "signer_candidate"
                if version == ref["object_id"] + "/" + ref["version_id"]
                else "other_version"
            )
