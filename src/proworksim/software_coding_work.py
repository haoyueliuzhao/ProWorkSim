"""Product provenance independent of publishing, review, and final signing."""

from copy import deepcopy


def scope_key(w, task):
    package = w.dynamic()["work"][task]
    state = w._task(task)
    return dict(
        owner=state["owner"],
        revision=state["revision"],
        epoch=w.epoch(task),
        scope=sorted(package["scope"]),
        files=sorted(package.get("file_scope") or ()),
        upstream=dict(state["dependency_revisions"]),
        upstream_epochs={k: w.epoch(k) for k in state["depends_on"]},
    )


def published(w, actor, patch_id):
    """Remember attribution at publication. Never mutate an immutable patch on later closure."""
    raw = w.dynamic()
    tid = raw["active_work"].get(actor)
    job = raw["work"].get(tid)
    if not job or job.get("children") or job["completion"] or actor not in job["authors"]:
        return
    if w._task(tid)["owner"] == actor:
        raw.setdefault("publication_scopes", {})[patch_id] = {tid: scope_key(w, tid)}


def current_publication(w, actor, task, identity):
    stamp = scope_key(w, task)
    for pid, p in reversed(w._software()["patches"].items()):
        if p["author"] != actor or p["source_reference"] != identity["source_reference"]:
            continue
        if p["task_snapshots"] or w.org_patch_identity(pid) != identity:
            continue
        if w.dynamic().get("publication_scopes", {}).get(pid, {}).get(task) == stamp:
            return pid
    return None


def complete(w, actor, project, task, patch_id=None):
    job = w._owned_leaf(actor, task)
    adopted = w._completed_file_contributions(actor, task)
    if actor not in job["authors"] and not adopted:
        w.org_reject(
            "Only authored or explicitly integrated work can be confirmed.",
            "code_authorship_required",
        )
    if w._conflicts(actor):
        w.org_reject(
            "Resolve merge conflicts before confirming this version.",
            "unresolved_integration_conflict",
        )
    w._require_ready(actor, task)
    if getattr(w, "repair_verification_goal", None):
        w._require_repair_witness(actor, task)
    identity = w.org_current_identity(actor)
    test = w._fresh_test(actor, identity, [task], must_pass=True)
    prior = current_publication(w, actor, task, identity)
    if patch_id is None:
        patch_id = prior or w._fixed_for(actor, [task], "Release tested prerequisite")
    patch = w._patch(patch_id)
    bound = patch["task_snapshots"].get(task)
    if patch_id != prior and not (
        bound
        and bound["revision"] == w._task(task)["revision"]
        and patch["author"] == actor
        and w.org_patch_identity(patch_id) == identity
        and w._artifact_current(patch)
    ):
        w.org_reject(
            "Select a current publication of this work or omit patch_id.",
            "dynamic_completion_version",
        )
    stamp = scope_key(w, task)
    record = dict(
        kind="code",
        patch_id=patch_id,
        author=actor,
        identity=identity,
        work_epoch=stamp["epoch"],
        task_revision=stamp["revision"],
        test_sequence=test["sequence"],
        dependency_epochs=stamp["upstream_epochs"],
        confirmed_scope=stamp,
    )
    if adopted:
        record["integrated_file_contributions"] = adopted
    job["completion"] = record
    event = w._event_dynamic(
        actor,
        "work_locally_completed",
        task_id=task,
        completion=deepcopy(record),
        official_success_known=False,
    )
    return dict(event_sequence=event["sequence"], **deepcopy(record), official_score=None)


def retained(w, actor, completion):
    """Require actual inclusion and retained paths. Unrelated edits elsewhere are allowed."""
    pid = completion["patch_id"]
    patch = w._patch(pid)
    if (
        patch["author"] != completion["author"]
        or w.org_patch_identity(pid) != completion["identity"]
    ):
        return False
    local = w._bundle(actor)[2]
    if actor != patch["author"] and pid not in local["included_patch_ids"]:
        return False
    source = w._bundle(actor, patch_id=pid)[2]
    return all(
        local[k].get(path) == source[k].get(path)
        for path in patch["changed_paths"]
        for k in ("files", "entry_metadata")
    )


def record_start(w, actor, task):
    """Remember the exact upstream products actually present when authorized editing began."""
    raw = w.dynamic()
    prerequisites = w._task(task)["dependency_revisions"]
    if not prerequisites:
        return
    incoming = {}
    for parent in prerequisites:
        c = raw["work"][parent]["completion"]
        if c and c["kind"] == "code" and retained(w, actor, c):
            incoming[parent] = c["patch_id"]
    if incoming:
        raw.setdefault("adopted_at_start", {})[task] = dict(
            scope=scope_key(w, task),
            patches=incoming,
            source=w.org_current_identity(actor)["source_reference"],
        )


def carried(w, actor, tid, parent, c):
    # A downstream author may build on top of the imported lines. This proves the
    # starting point only, never continued content equivalence or a passing test.
    raw = w.dynamic()
    start = raw.get("adopted_at_start", {}).get(tid)
    return bool(
        start
        and raw["active_work"].get(actor) == tid
        and start["scope"] == scope_key(w, tid)
        and start["patches"].get(parent) == c["patch_id"]
        and (actor == c["author"] or c["patch_id"] in w._bundle(actor)[2]["included_patch_ids"])
    )


def gaps(w, actor, tid):
    issues = []
    for parent, revision in w._task(tid)["dependency_revisions"].items():
        c = w.dynamic()["work"][parent]["completion"]
        if not w._completion_current(parent) or w._task(parent)["revision"] != revision:
            issues.append(dict(kind="upstream_not_current", task_id=parent))
        elif c["kind"] == "evidence":
            if not w._same_contents(actor, c["identity"]) or (
                c["author"] != actor
                and c["evidence_id"] not in w.dynamic()["evidence_adoptions"].get(actor, {})
            ):
                issues.append(
                    dict(
                        kind="upstream_evidence_version_not_adopted",
                        task_id=parent,
                        evidence_id=c["evidence_id"],
                    )
                )
        elif not carried(w, actor, tid, parent, c) and not retained(w, actor, c):
            pid = c["patch_id"]
            if pid in w._bundle(actor)[2]["included_patch_ids"] or actor == c["author"]:
                issues.append(dict(kind="upstream_content_changed", task_id=parent, patch_id=pid))
            else:
                issues.append(
                    dict(
                        kind="upstream_patch_not_adopted",
                        task_id=parent,
                        patch_id=pid,
                        next_explicit_action=dict(
                            tool="integrate_patch", arguments=dict(patch_id=pid)
                        ),
                    )
                )
    return issues


def readiness(w, actor, project, task_id):
    raw = w.dynamic()
    job = raw["work"].get(task_id)
    if not job or job["children"]:
        return dict(ready=False, gaps=[dict(kind="leaf_required")])
    owner = w._task(task_id)["owner"]
    issues = []
    if actor != owner:
        issues.append(dict(kind="not_owner", owner=owner))
    if job["completion"]:
        issues.append(
            dict(kind="completed_or_stale_package_requires_reopen", next_tool="reopen_work")
        )
    if job["reviewer"] == actor and actor == owner:
        issues.append(dict(kind="self_review_conflict"))
    issues.extend(gaps(w, actor, task_id))
    return dict(
        task_id=task_id,
        owner=owner,
        reviewer=job["reviewer"],
        mode=raw["modes"].get(task_id, "implementation"),
        work_epoch=w.epoch(task_id),
        ready=not issues,
        gaps=issues,
        no_automatic_assignment=True,
    )
