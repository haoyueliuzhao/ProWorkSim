"""Public repair signals, immutable peer retests and version-bound scheduling for coding teams."""

from . import software_candidate_history as history
from . import software_coding_work as work
from .software_context_builder_v230 import identity
from .software_work_scope import PROJECT

SIGNER = "member_001"


def retest_allowed(w, actor, patch):
    """Permission to test a published version only. No approval or closure authority."""
    if patch["author"] == actor or not w._artifact_current(patch):
        return False
    ref = patch["source_reference"]
    if not w._can_read(actor, PROJECT, w.state["artifacts"][ref["object_id"]], ref["version_id"]):
        return False
    if patch["task_snapshots"]:
        return bool(w._review_scopes(actor, patch))
    return True


def publication_tasks(w, patch):
    """A current scope stamp can route D5 without turning a free publication into a work receipt."""
    if patch["task_snapshots"]:
        return list(patch["task_snapshots"])
    scopes = w.dynamic().get("publication_scopes", {}).get(patch["patch_id"], {})
    return [
        tid
        for tid, stamp in scopes.items()
        if tid in w.dynamic()["work"] and stamp == work.scope_key(w, tid)
    ]


def repair_state(w, active):
    from .software_team_v328_3 import world_evidence

    live = sorted(active)
    versions = {m: history.share_state(w, m) for m in live}
    tests_only = any(v["kind"] == "test_only" for v in versions.values()) and not any(
        v["kind"] == "non_test_changes" for v in versions.values()
    )
    failures = []
    recheck = []
    for m in live:
        if not history.history(w, m):
            continue
        review = world_evidence(w, m)
        for risk in review["risks"]:
            if risk["relation"] == "EARLIER_FAILURE_RECHECK":
                recheck.append([m, risk["sequence"]])
            else:
                failures.append(
                    dict(
                        member=m,
                        version=versions[m]["version"],
                        test=risk["sequence"],
                        new_regression=bool((risk.get("contrast") or {}).get("pass_to_failure")),
                    )
                )
    # Reviewer failures belong to the exact immutable patch, never to the reviewer's workspace.
    review_failures = []
    tests = list(w.audit_state()["tests"].values())
    for t in tests:
        if t["execution_status"] != "FAILED" or not t.get("executed_case_count"):
            continue
        ref = t["source_reference"]
        for pid, p in w._software()["patches"].items():
            owner = p["author"]
            if owner == t["worker_id"] or owner not in versions or p["source_reference"] != ref:
                continue
            if versions[owner]["version"] == ref["version_id"] and w._artifact_current(p):
                from .software_team_v328_3 import evidence

                unresolved = evidence(
                    tests, w.audit_state().get("public_case_journals", {}), t["worker_id"], t
                )
                if not any(r["sequence"] == t["test_sequence"] for r in unresolved["risks"]):
                    continue
                review_failures.append(
                    dict(
                        patch=pid, member=owner, version=ref["version_id"], test=t["test_sequence"]
                    )
                )
                break
    # These are coarse work facts. Never disclose a private diff or private test contents.
    return dict(
        test_only=tests_only,
        failures=failures,
        recheck=recheck,
        editors={m: sorted(p) for m in live if (p := w._editable_packages(m))},
        review_failures=review_failures[-3:],
        needs_repair=bool(failures or review_failures or tests_only),
    )


def turns(w, rt, live, priority):
    """Schedule productive work on existing access. Never grant edit rights via TURN."""
    if SIGNER not in live:
        return
    state = repair_state(w, live)
    patches = w._software()["patches"]
    for m in sorted(live - set(priority)):
        status = history.share_state(w, m)
        if state["needs_repair"] and m in state["editors"] and not w._conflicts(m):
            # A repeat of an identical failure or an OSA-only state change must not reschedule itself.
            stamp = identity(
                [
                    status["version"],
                    state["test_only"],
                    sorted(
                        {
                            (r["member"], r["version"])
                            for r in state["failures"] + state["review_failures"]
                        }
                    ),
                    state["editors"][m],
                ]
            )[:16]
            if stamp not in rt.roles[m].get("repair_seen", []):
                yield (
                    m,
                    dict(role="repair_candidate", version=status["version"], signal=stamp),
                    "Prioritize an existing editor for a repair and recheck, or a concrete blocker",
                )
        if (
            m == SIGNER
            and status["state"] == "unpublished"
            and status["kind"] == "non_test_changes"
            and len(live) > 1
            and not w._conflicts(m)
        ):
            if rt.roles[m].get("publication_request") != status["version"]:
                yield (
                    m,
                    dict(role="release_candidate", version=status["version"]),
                    "Offer signer publication for an independent read-only check",
                )
        for pid, patch in reversed(patches.items()):
            author = patch["author"]
            if author not in live or not retest_allowed(w, m, patch):
                continue
            if history.share_state(w, author)["version"] != patch["source_reference"]["version_id"]:
                continue
            if not any(not history.test_asset(p) for p in patch["changed_paths"]):
                continue
            if m != SIGNER and author != SIGNER:
                continue
            if pid in rt.roles[m].get("review_seen", []):
                continue
            if any(
                t["worker_id"] == m
                and t["source_reference"] == patch["source_reference"]
                and t.get("executed_case_count")
                for t in w.audit_state()["tests"].values()
            ):
                continue
            yield (
                m,
                dict(
                    role="check_publication",
                    publication=pid,
                    version=patch["source_reference"]["version_id"],
                ),
                f"Independent read-only check of {pid} from {author} before adoption",
            )
            break


def remember(rt, op):
    if op["operation"] != "TURN":
        return
    r = rt.roles[op["member"]]
    if op.get("role") == "repair_candidate":
        r.setdefault("repair_seen", []).append(op["signal"])
        r["repair_version"] = op["version"]
    if op.get("role") == "check_publication":
        r.setdefault("review_seen", []).append(op["publication"])
        r["review_request"] = op["publication"]


def advise(ctx, names, state):
    repair = state.get("repair")
    if not repair:
        return
    if repair["needs_repair"] or repair["recheck"]:
        ctx["repair_status"] = repair
    if ctx.get("conflicts"):
        return
    hint = None
    if state.get("review_request") and "open_patch_review" in names:
        pid = state["review_request"]
        ctx["independent_check"] = dict(
            patch_id=pid,
            step="run_patch_review_tests" if pid in state["opened"] else "open_patch_review",
            purpose="Read-only. Report observed behavior and version to the signer. Do not merge just to test.",
        )
    if repair["needs_repair"]:
        if repair["test_only"]:
            hint = "Active changes are tests only. A reproduction is not an implementation. Check whether the issue requires a product change."
        elif any(f["new_regression"] for f in repair["failures"]):
            hint = "A check that passed on the original failed on a changed version. A different passing check does not clear it."
        else:
            hint = "An executed check failed on a current version. Establish whether the check or the implementation is wrong."
        hint += (
            " Use your edit scope for the relevant change, recheck the failed behavior and share the result."
            if "replace_file" in names
            else " Route evidence to a listed editor, or request access if none can repair."
        )
    elif repair["recheck"]:
        hint = "Earlier failures await a recheck on changed content. Recheck the same behavior before treating it as resolved."
    if hint:
        ctx["repair_advice"] = hint
        if state.get("repair_assigned"):
            ctx["priority_work"] = "Repair or report a concrete blocker on this version."
        if "submit_integration" in names and ctx.get("budget", {}).get("submission_decision"):
            ctx["next_choice"] = (
                "This may be the last signer action. Weigh the recorded risks. submit_integration({}) signs this version; signing remains your decision."
            )
        elif (
            not state.get("review_request")
            and not ctx.get("publication_request")
            and not ctx.get("next_choice", "").startswith("Your current version is private")
        ):
            ctx["next_choice"] = (
                "Consider repair_advice before further diagnosis, verification or submission."
            )


def structural_paths(base, local, incoming, paths):
    def entry(tree, p):
        if p in tree["files"]:
            return tree["files"][p], tree["entry_metadata"][p]

    result = {}
    for p in paths:
        b, ours, r = [entry(t, p) for t in (base, local, incoming)]
        if b == ours or b == r or ours == r:
            continue
        if (
            b
            and ours
            and r
            and b[1] == ours[1] == r[1]
            and b[1]["kind"] == "file"
            and b[1]["encoding"] == "utf-8"
        ):
            continue
        result[p] = dict(
            local="present" if ours else "deleted", incoming="present" if r else "deleted"
        )
    return result


def conflicts(w, actor, pid):
    p = w._patch(pid)
    _, ver, local = w._bundle(actor, write=True)
    _, _, base = w._bundle(actor, reference=w._integration_base_reference(actor, p))
    _, _, remote = w._bundle(actor, reference=p["source_reference"])
    return ver, structural_paths(base, local, remote, p["changed_paths"])


def resolve_structure(w, actor, pid, structure):
    ver, required = conflicts(w, actor, pid)
    selected = {s["path"]: s["side"] for s in structure["choices"]}
    if (
        ver != structure["current"]
        or not required
        or len(selected) != len(structure["choices"])
        or selected.keys() != required.keys()
    ):
        w.org_reject(
            "Confirm each current structural conflict exactly once.",
            "stale_structure_selection",
            current=ver,
            conflicts=required,
        )
    for path in selected:
        w._writable(path)
    return selected


def test_choices(w, actor):
    """Validated public selectors related to edits. Cache by actor and immutable source."""
    from .software_worker_feedback import target_candidates

    items = history.history(w, actor)
    entry = getattr(w, "public_test_entry", None)
    if not items or not items[-1]["changed"] or not entry or not entry.get("argv"):
        return []
    cache = w.__dict__.setdefault("_repair_selectors", {})
    record = items[-1]
    stamp = (actor, record["files"], record["metadata"])
    if stamp not in cache:
        cache[stamp] = target_candidates(
            entry, w._bundle(actor)[2], dict(targets=[]), record["changed"][:12]
        )
    return cache[stamp]
