"""Derive the next explicit delivery decisions from the same work, permission and test records as execution."""

from .software_graph_execution_v230 import CALL_BOUND

SIGNER = "member_001"


def needs_address(world, patch, peer):
    if peer == patch["author"] or not world._artifact_current(patch):
        return False
    granted = world._review_scopes(peer, patch)
    for tid in patch["task_snapshots"]:
        work = world.dynamic()["work"][tid]
        if (
            tid in granted
            or not world._review_needed(tid)
            or peer in work["authors"]
            or work["reviewer"] not in (None, peer)
        ):
            continue
        completion = work["completion"]
        if completion and completion.get("patch_id") != patch["patch_id"]:
            continue
        review = world._review_for_completion(tid)
        if not review:
            return True
    return False


def review_route(world, package, members):
    tid = package["task_id"]
    completion = package["completion"] or {}
    if (
        completion.get("kind") != "code"
        or "independent_current_review" not in package["missing"]
        or not world._completion_current(tid)
    ):
        return []
    patch = world._patch(completion["patch_id"])
    pid, author = patch["patch_id"], patch["author"]
    if not world._artifact_current(patch):
        return []
    decision = world._review_for_completion(tid)
    if decision and decision["decision"] == "request_changes" and decision["patch_id"] == pid:
        return [
            dict(
                actor=package["owner"],
                tool="reopen_work",
                task_id=tid,
                patch_id=pid,
                rework_required=True,
                review_id=decision["review_id"],
                arguments=dict(
                    task_id=tid, reason="Address the independent review " + decision["review_id"]
                ),
                note="Inspect the reviewer's findings and publish the revised work for a new decision.",
            )
        ]
    authors = set(world.dynamic()["work"][tid]["authors"])
    peers = sorted(members - {author})
    assigned = package.get("reviewer")
    if assigned:
        peers = [assigned] if assigned in peers else []
    # A successor can review the predecessor's delta only when the native graph grants that scope.
    allowed = [m for m in peers if tid in world._review_scopes(m, patch)]
    # Prefer a reviewer already authorized, then an open work channel.
    peers = allowed or sorted(
        (m for m in peers if m not in authors),
        key=lambda m: not all(world._work_link(t, author, m) for t in patch["task_snapshots"]),
    )
    if not peers or (not allowed and author not in members):
        blocker = (
            "This published contribution has no available independent reviewer."
            if not peers
            else "The patch author cannot make the required handoff."
        )
        return [
            dict(
                actor=SIGNER,
                tool="send_message",
                task_id=tid,
                patch_id=pid,
                organization_needed=True,
                arguments=dict(
                    recipient="organization_strategy",
                    task_id=tid,
                    organization_request=dict(
                        blocker=blocker,
                        needed_change="Provide an eligible reviewer with access to this version.",
                        expected_product="Independent version-bound review.",
                    ),
                ),
            )
        ]
    peer = peers[0]
    steps = []

    def step(member, tool, arguments, **extra):
        return dict(
            actor=member, tool=tool, arguments=arguments, task_id=tid, patch_id=pid, **extra
        )

    if not allowed:
        linked = all(world._work_link(t, author, peer) for t in patch["task_snapshots"])
        steps.append(
            step(
                author,
                "handoff_patch",
                dict(
                    patch_id=pid,
                    to_member=peer,
                    message="Please independently review this fixed contribution.",
                ),
                needs_channel=not linked,
                note="Formally address this patch to its reviewer."
                if linked
                else "Request its work channel; repeat the handoff after the channel is granted.",
            )
        )
    identity = world.org_patch_identity(pid)
    view = world.dynamic().get("review_views", {}).get(peer, {}).get(pid)
    current = world.org_current_identity(peer)
    adopted = pid in world._bundle(peer)[2]["included_patch_ids"] and all(
        current[k] == identity[k] for k in ("files_sha256", "entry_metadata_sha256")
    )
    # Match native acceptance: an opened immutable view requires a test after opening.
    opened = bool(view and view["identity"] == identity)
    test = (
        world._latest_same_version_test(peer, identity if opened else current)
        if opened or adopted
        else None
    )
    cutoff = max(
        (world.dynamic()["reopened_at"].get(t, 0) for t in patch["task_snapshots"]), default=0
    )
    if opened:
        cutoff = max(cutoff, view["event_sequence"])
    if not opened and not adopted:
        steps.append(step(peer, "open_patch_review", {"patch_id": pid}))
    if not test or test["sequence"] <= cutoff:
        immutable = opened or not adopted
        steps.append(
            step(
                peer,
                "run_patch_review_tests" if immutable else "run_tests",
                {"patch_id": pid} if immutable else {},
                choose="public test selection",
            )
        )
        test = None
    steps.append(
        step(
            peer,
            "org_review_patch",
            {"patch_id": pid},
            choose="Decide accept or request_changes and supply your own reason.",
            existing_test=test["sequence"] if test else None,
            test_passed=test.get("passed") if test else None,
        )
    )
    return steps


def explain_vacant_reviews(world, readiness):
    for pkg in readiness["package_chain"]["packages"]:
        if not (
            pkg.get("independent_review_required")
            and not pkg.get("reviewer")
            and "independent_current_review" in pkg["missing"]
        ):
            continue
        tid, owner = pkg["task_id"], pkg["owner"]
        available = (
            world.available_workers() - {owner} - set(world.dynamic()["work"][tid]["authors"])
        )
        availability = getattr(world, "runtime_availability", None)
        if callable(availability):
            available -= {
                m for m, v in availability().items() if v.get("can_receive_work") is False
            }
        eligible = sorted(available)
        pkg["vacant_review"] = dict(
            owner=owner,
            eligible=eligible,
            task_id=tid,
            next_tool="assign_verification" if eligible else "send_message",
            purpose="Owner calls assign_verification with this task_id, one eligible reviewer, and a reason."
            if eligible
            else "Ask organization_strategy for an eligible independent reviewer.",
        )
        existing_route = next(
            (r for r in readiness.get("review_routes", []) if r and r[0].get("task_id") == tid),
            None,
        )
        if existing_route:
            pkg["vacant_review"].update(
                next_tool=existing_route[0]["tool"],
                next_actor=existing_route[0]["actor"],
                existing_route=existing_route[0],
                purpose="Use the already available review route for this published patch.",
            )
            continue
        if eligible and not any(
            a.get("tool") == "assign_verification" and a.get("task_id") == tid
            for a in readiness["next_actions"]
        ):
            readiness["next_actions"].insert(
                0,
                dict(
                    actor=owner,
                    tool="assign_verification",
                    task_id=tid,
                    eligible_reviewers=eligible,
                ),
            )


def supplement(world, readiness, members=None):
    if readiness.get("terminal"):
        return readiness
    packages = readiness["package_chain"]["packages"]
    missing_review = any(
        "independent_current_review" in p["missing"]
        and p.get("completion", {})
        and p["completion"].get("kind") == "code"
        for p in packages
    )
    if missing_review and members is None:
        members = world.available_workers()
        availability = getattr(world, "runtime_availability", None)
        if callable(availability):
            members = members - {
                m for m, v in availability().items() if v.get("can_receive_work") is False
            }
    routes = []
    for pkg in packages if missing_review else ():
        route = review_route(world, pkg, members)
        if route:
            routes.append(route)
    if routes:
        readiness["review_routes"] = routes
        covered = {r[0]["task_id"] for r in routes}
        other = [
            a
            for a in readiness.get("next_actions", [])
            if not (a.get("task_id") in covered and "org_review_patch" in a.get("tools", []))
        ]
        readiness["next_actions"] = [r[0] for r in routes] + other
    explain_vacant_reviews(world, readiness)
    gaps = readiness["gaps"]
    if (
        readiness["package_chain"]["package_chain_ready"]
        and readiness["final_validation"].get("exact_final_test")
        and all(g.get("kind") == "final_tree_not_fixed" for g in gaps)
        and readiness["final_validation"]["tree_hash"] != world.baseline_tree(SIGNER)
    ):
        if gaps:
            readiness["on_explicit_submission"] = ["pin_tested_final_tree"]
            readiness.update(ready_to_submit=True, state="READY_TO_SUBMIT", gaps=[])
        readiness["next_actions"] = [
            dict(
                actor=SIGNER,
                tool="submit_integration",
                arguments={},
                note="Your explicit submission pins the tested final integration.",
            )
        ]
        readiness["explicit_submission_available"] = True
    return readiness


def closing_sequence(ready, *, signer_finishing=False):
    """Estimate work still to be done, with one sign-off after the prerequisites."""
    sequence = []
    seen = set()
    if ready.get("terminal") or any(
        g.get("kind") == "unresolved_final_integration_conflicts" for g in ready.get("gaps", [])
    ):
        return []
    for route in ready.get("review_routes", []):
        for action in route:
            if action.get("rework_required"):
                return []  # The new code and its closing steps are not yet known.
            key = (action["actor"], action["tool"], action["patch_id"])
            if key not in seen:
                sequence.append(action)
                seen.add(key)
    needs_final_test = not ready["final_validation"].get("exact_final_test")
    if not sequence and not (
        ready.get("ready_to_submit")
        or (ready["package_chain"]["package_chain_ready"] and needs_final_test)
        or signer_finishing
    ):
        return []
    if signer_finishing and (ready["final_validation"].get("public_failure_summary") or {}).get(
        "open_count"
    ):
        # One worker opportunity to investigate or amend; additional work may be necessary.
        sequence.append(dict(actor=SIGNER, tool=None, purpose="resolve outstanding public failure"))
    for pkg in ready["package_chain"]["packages"]:
        if "integrate_partner_patch" in pkg["missing"] and (pkg.get("completion") or {}).get(
            "patch_id"
        ):
            sequence.append(
                dict(
                    actor=SIGNER,
                    tool="integrate_patch",
                    arguments={"patch_id": pkg["completion"]["patch_id"]},
                )
            )
    if needs_final_test or any(s["tool"] == "integrate_patch" for s in sequence):
        sequence.append(dict(actor=SIGNER, tool="run_tests", arguments={}))
    sequence.append(dict(actor=SIGNER, tool="submit_integration", arguments={}))
    return sequence


def request_bounds(budget):
    """Nearest-rank P95 of each member's last 20 settled action reservations."""
    samples = {}
    for row in reversed(list(budget.get("records", {}).values())):
        member = row.get("member")
        if not member or row.get("usage_id") == "condenser" or row.get("status") != "settled":
            continue
        recent = samples.setdefault(member, [])
        if len(recent) == 20:
            continue
        reservation = row.get("reservation") or {}
        size = reservation.get("input_token_reservation")
        output = (reservation.get("preparation", {}).get("output_budget_adjustment") or {}).get(
            "maximum_output_tokens", reservation.get("output_token_reservation", 32_768)
        )
        if type(size) is int and size > 0 and type(output) is int and output > 0:
            recent.append(size + output)
    return {m: sorted(v)[(95 * len(v) + 99) // 100 - 1] for m, v in samples.items() if v}


def opening_reserve(budget, members):
    bounds = request_bounds(budget)
    reviewer = next((m for m in members if m != SIGNER), None)
    roles = (SIGNER, reviewer, SIGNER) if reviewer else (SIGNER,)
    estimate = sum(bounds.get(m, CALL_BOUND) for m in roles)
    if reviewer and any(m not in bounds for m in roles):
        return max(400_000, estimate)
    return estimate


def reserved_tokens(sequence, bounds):
    return sum(bounds.get(s["actor"], CALL_BOUND) for s in sequence)
