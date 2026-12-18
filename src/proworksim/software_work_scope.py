"""A proposed file assignment becomes writable only after the organization activates it."""

import re

from .repository_sources_v054 import validate_path, is_readonly
from .software_coding_policy import repairs_conflict
from .software_collaboration_v030 import MAX_CREATED_TASKS
from .software_organization_patch_v247 import PROJECT, sha
from .software_organization_world_v211 import EDIT_TOOLS

FILE = re.compile(r"(?<![\w./-])(?:[\w.-]+/)*(?:[\w-]+\.)+[\w-]+(?![\w/-])")
COMMITMENT = re.compile(
    r"\b(?:my file set|my files?|I(?:'ll| will| shall| can)? (?:own|take|write|author|edit|implement))\b|我(?:负责|将修改)",
    re.I,
)
ASSIGNMENT = re.compile(
    r"(?:\byou\s+(?:own|take|handle|author|edit|implement)\b|^\s*[-*]?\s*you\b|\bplease (?:take|edit|implement)\b|\bconfirmed\b.*?\byour\b|由你|请你负责|确认由你)",
    re.I,
)


def named_files(text, files):
    return sorted({p for p in FILE.findall(text) if p in files})


def committed_files(body, files):
    proposed = set()
    follow_list = False
    for line in body.splitlines():
        match = COMMITMENT.search(line)
        if match:
            tail = line[match.end() :]
            proposed.update(named_files(tail, files))
            follow_list = not FILE.search(tail)
        elif follow_list and re.match(r"^\s*[-*]\s+", line):
            proposed.update(named_files(line, files))
        else:
            follow_list = False
    return proposed


def offered_files(text, expected, files):
    mentions = set()
    for line in text.splitlines():
        if match := ASSIGNMENT.search(line):
            mentions.update(FILE.findall(line[match.end() :]))
    matched = set(expected) & mentions
    for mention in mentions - set(expected):
        if "/" not in mention or mention in files:
            continue
        matches = [f for f in files if f.endswith("/" + mention)]
        if len(matches) == 1 and matches[0] in expected:
            matched.add(matches[0])
    return sorted(matched), bool(mentions)


def file_request(world, req):
    """Read explicitly offered files, or exact repository paths in an addressed change request."""
    task = req["task"]
    if task not in world.dynamic()["work"] or req.get("owner_confirmation_required"):
        return None
    owner = world._task(task)["owner"]
    scope = req.get("file_scope")
    if scope:
        return scope["worker"], sorted(scope["paths"])
    if req.get("explicit_scope_only") or owner == req["sender"]:
        return None
    change = req.get("needed_change", "")
    # Inspect the requested change, not paths casually mentioned in the diagnosis.
    if not re.search(
        r"\b(?:assign|delegate|transfer|split|writable|edit|ownership|file[ -]scope|"
        r"write (?:access|permission)|permission to (?:modify|write))\b|分配|拆分|编辑权限|文件权限",
        change,
        re.I,
    ):
        return None
    _, _, base = world._bundle(owner, baseline=True)
    paths = named_files(change, base["files"])
    return (req["sender"], paths) if paths else None


def scope_conflict(world, task, worker, paths):
    if any(re.fullmatch(r"obj-[0-9a-fA-F]{24}(?:/v[0-9]+)?", path) for path in paths):
        return "Workspace IDs are not files. Ask the author to publish the version."
    parent = world.dynamic()["work"].get(task)
    if not parent or parent["completion"] or parent["children"] or parent.get("file_scope"):
        return "Choose unfinished implementation work."
    if world.dynamic()["modes"].get(task, "implementation") == "evidence":
        return "This package covers evidence only."
    owner = world._task(task)["owner"]
    if worker == owner or not {worker, owner} <= world.available_workers():
        return "Choose another available project member."
    if world._dependency_gaps(worker, task):
        return "Complete and adopt the prerequisite work before delegating these files."
    if len(world._software()["tasks"]) >= MAX_CREATED_TASKS:
        return "The task registry is full."
    if not 1 <= len(paths) <= 16 or len(paths) != len(set(paths)):
        return "Choose distinct repository-relative files."
    if any(a.startswith(b + "/") for a in paths for b in paths if a != b):
        return "One selected file cannot also be another selected file's directory."
    if any(
        not p["completion"] and set(paths).intersection(p.get("file_scope", ()))
        for p in world.dynamic()["work"].values()
    ):
        return "A scoped package already owns one of these files."
    _, _, a = world._bundle(owner)
    _, _, b = world._bundle(worker)
    for path in paths:
        try:
            validate_path(path)
        except ValueError:
            return "Choose canonical repository-relative files."
        if is_readonly(path, world._software()["case"]["file_policy"]):
            return "The repository policy makes a selected file read-only."
        if path not in a["files"] and (
            any(p.startswith(path + "/") for p in a["files"])
            or any(
                "/".join(path.split("/")[:i]) in a["files"] for i in range(1, len(path.split("/")))
            )
        ):
            return "Select file paths that do not collide with existing files or directories."
        if a["entry_metadata"].get(path) != b["entry_metadata"].get(path) or a["files"].get(
            path
        ) != b["files"].get(path):
            return "Publish and adopt the same file version before assigning these paths."
    return None


def offers(world):
    for req in world.audit_state()["requests"].values():
        if req["status"] != "pending":
            continue
        selected = file_request(world, req)
        if not selected:
            continue
        worker, paths = selected
        if not scope_conflict(world, req["task"], worker, paths):
            package = "files_" + req["id"]
            if package not in world._software()["tasks"]:
                yield dict(
                    dimension="D2",
                    operation="SCOPE_WORK",
                    member=worker,
                    task=req["task"],
                    package=package,
                    paths=paths,
                    request=req["id"],
                )


def create(world, operation, reason):
    worker, task, pkg = operation["member"], operation["task"], operation["package"]
    paths = operation["paths"]
    if problem := scope_conflict(world, task, worker, paths):
        world.org_reject(problem, "invalid_file_grant")
    owner = world._task(task)["owner"]
    # Keep the in-progress original leaf, its patches and authors intact. Both leaves close natively.
    world._action_create_task(
        owner, PROJECT, pkg, "Implement or test the delegated files: " + ", ".join(paths)
    )
    world._action_claim_task(worker, PROJECT, pkg, reason)
    world.dynamic()["work"][pkg] = dict(
        scope=list(world.dynamic()["work"][task]["scope"]),
        children=[],
        authors=[],
        reviewer=None,
        completion=None,
        file_scope=list(paths),
        related_task=task,
    )
    for upstream in world._task(task)["depends_on"]:
        world._action_declare_dependency(worker, PROJECT, pkg, upstream)
    world._event_dynamic(
        worker,
        "file_scope_activated",
        task_id=pkg,
        related_task=task,
        paths=paths,
        request=operation["request"],
        accountable_owner=owner,
    )


def check_edit(world, actor, tool, args):
    if tool not in EDIT_TOOLS:
        return
    work = world.dynamic()["work"]
    scoped = {t: r for t, r in work.items() if r.get("file_scope")}
    if not scoped:
        return
    task = world.dynamic()["active_work"].get(actor)
    if not task:
        eligible = world._editable_packages(actor)
        task = eligible[0] if len(eligible) == 1 else None
    paths = {args.get("path")}
    if tool == "rename_file":
        paths.add(args.get("new_path"))
    if task in scoped and not paths.issubset(scoped[task]["file_scope"]):
        world.org_reject(
            "This package can modify only its assigned files.",
            "outside_file_scope",
            task_id=task,
            paths=scoped[task]["file_scope"],
        )
    for tid, row in scoped.items():
        if tid != task and not row["completion"] and paths.intersection(row["file_scope"]):
            # File ownership still governs implementation. The signer may resolve
            # their own live, recorded text merge in an otherwise editable package.
            if task not in scoped and repairs_conflict(world, actor, task, tool, args):
                continue
            world.org_reject(
                "An active package already owns this file.",
                "file_scope_reserved",
                task_id=tid,
                owner=world._task(tid)["owner"],
            )


def coordination(world, actor, args, result):
    """A corroborated file commitment is a public decision opportunity. It never grants edit rights."""
    seq = result.get("message_sequence")
    peer = args.get("recipient")
    if not seq or args.get("task_id") != "root_goal" or peer not in world.available_workers():
        return
    requests = world.audit_state()["requests"]
    body = args.get("body", "")
    for req in reversed(requests.values()):
        if (
            req.get("owner_confirmation_required")
            and req["sender"] == peer
            and world._task(req["task"])["owner"] == actor
        ):
            _, _, base = world._bundle(actor, baseline=True)
            expected = req["file_scope"]["paths"]
            confirmed, _ = offered_files(body, expected, base["files"])
            if confirmed == expected:
                req.update(
                    status="pending", owner_confirmation_required=False, confirmation_sequence=seq
                )
                req["needed_change"] = (
                    "The owner confirmed the named files. Assess granting this worker their scoped package."
                )
                req["message_sequences"].append(seq)
                result["strategy_request"] = dict(req)
                return
    leaves = [
        t
        for t, row in world.dynamic()["work"].items()
        if not row["children"] and not row["completion"] and world._task(t)["owner"] == peer
    ]
    if len(leaves) != 1 or world._editable_packages(actor):
        return
    work = leaves[0]
    if not COMMITMENT.search(body):
        return
    _, _, base = world._bundle(actor, baseline=True)
    proposed = committed_files(body, base["files"])
    if not proposed:
        return
    for event in reversed(world.state["software_events"][: seq - 1]):
        if (
            event.get("kind"),
            event.get("actor_id"),
            event.get("recipient"),
            event.get("task_id"),
        ) != ("work_message", peer, actor, "root_goal"):
            continue
        paths, mentioned = offered_files(event.get("body", ""), proposed, base["files"])
        if not mentioned:
            continue
        confirmed = set(paths) == proposed
        offer_sequence = event["sequence"]
        break
    else:
        confirmed, offer_sequence = False, None
    paths = sorted(proposed)
    key = sha(["file_scope", work, actor, peer, paths, world.epoch(work)])[:20]
    if key not in requests:
        requests[key] = dict(
            id=key,
            sender=actor,
            task=work,
            status="pending" if confirmed else "awaiting_owner_confirmation",
            version=world.control()["version"],
            event_sequence=seq,
            message_sequences=[s for s in (offer_sequence, seq) if s is not None],
            owner_confirmation_required=not confirmed,
            file_scope=dict(worker=actor, paths=paths),
            blocker="The peer agreed to work on files but has no editable package.",
            needed_change=(
                "Ask the owner to confirm the exact file names; their references differ."
                if not confirmed
                else "Assess the named files or return the work to its owner."
            ),
            expected_product="An authored file change delivered to the owner.",
        )
    result["strategy_request"] = dict(requests[key])
