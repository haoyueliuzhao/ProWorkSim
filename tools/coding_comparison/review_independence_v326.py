"""Read only archived v326 inputs, receipts and versions. No reasoning text in the output."""

import json
from collections import Counter
from hashlib import sha256

from audit_local_v326 import DEST, GEN, EDITS, collect, parse_call, read, seen


def digest(text):
    return sha256(text.encode()).hexdigest()


def inspect(base, arm):
    raw = collect(base, arm)
    ep = base / "episode"
    outcomes = read(ep / "boundary.json")["outcomes"]
    calls = [c for c in read(base / "local-calls.json") if c["role"] == "worker"]
    # A final admission refusal has no worker request or tool action.
    if len(outcomes) == len(calls) + 1 and outcomes[-1].get("status") == "team_budget_exhausted":
        assert outcomes[-1]["action_performed"] is False
        outcomes = outcomes[:-1]
    worker_tokens = Counter()
    steps = []
    notes = []
    for i, (c, r) in enumerate(zip(calls, outcomes, strict=True), 1):
        loc = ep / "api" / c["request"]
        action, args = parse_call(read(loc / "http_response.raw"))
        actor = c["member"]
        assert actor == r["worker_id"]
        worker_tokens[actor] += c["total_tokens"]
        result = r.get("response") or {}
        ok = result.get("ok", False)
        if ok and action == "work_note":
            notes.append((i, actor, args["text"]))
        steps.append((i, actor, loc, action, args, ok, result.get("result") or {}))
    reads = {}
    duplicate_reads = []
    workspaces = {}
    visits = {}
    edits = {}
    notes_seen = set()
    note_followup = set()
    tests = []
    peer_checks = []
    first_peer = {}
    conflict_warnings = []
    shares = {}
    own_checks = []
    cited_checks = []
    merges = []
    patches = {}
    applied = []
    other_merges = []
    warnings = []
    diagnostics = []
    for i, actor, loc, action, args, ok, result in steps:
        wire = read(loc / "http_request.raw")
        messages = wire["messages"]
        obs = json.loads(messages[-1]["content"])
        if actor == "member_001" and any(m["state"] == "text_conflict" for m in merges):
            conflict_warnings.append(
                dict(
                    step=i,
                    count_visible=seen("conflict_count", messages),
                    marker_visible=seen("<<<<<<< working-copy", messages),
                )
            )
        ws = obs["decision_context"]["workspace"]
        ctx = obs["decision_context"]
        if ctx.get("overlapping_changes"):
            warnings.append(i)
        for diag in ctx.get("verification_review", {}).get("diagnostics", []):
            diagnostics.append([i, diag["sequence"], diag["stage"], diag["current"]])
        v = ws["version"]
        workspaces.setdefault(actor, set()).add(v["object_id"])
        card = obs["task_context"].get("independent_evidence", {})
        if card.get("own_latest"):
            own_checks.append(i)
        if card.get("addressed_checks"):
            cited_checks.append(i)
        for step, m, note in notes:
            if m != actor and step < i:
                note_followup.add(step)
            if m != actor and step < i and seen(note, messages):
                notes_seen.add(step)
        if any(p["author"] != actor for p in ws["available"]) or any(
            m["recipient"] == actor and i in (m["first_reference"], m["first_full_text"])
            for m in raw["messages"]
        ):
            first_peer.setdefault(actor, i)
        if ok and action in ("fix_patch", "handoff_patch", "send_message"):
            shares.setdefault(actor, i)
        if ok and action == "read_file" and result.get("text"):
            visits.setdefault(actor, i)
            sig = (
                result["path"],
                result["start_character"],
                result["end_character"],
                digest(result["text"]),
            )
            prior = reads.setdefault(sig, {})
            if actor not in prior and prior:
                duplicate_reads.append([min(prior.values()), i])
            prior.setdefault(actor, i)
        if ok and action in EDITS - {"integrate_patch"}:
            edits.setdefault(args["path"], {}).setdefault(actor, i)
        if ok and action == "run_tests":
            tests.append(
                dict(
                    step=i,
                    actor=actor,
                    counts=result.get("counts"),
                    passed=result.get("passed"),
                    seq=result.get("test_sequence"),
                )
            )
        if card.get("addressed_checks"):
            peer_checks.extend(card["addressed_checks"])
        if ok and action == "fix_patch":
            patches[result["patch_id"]] = result
        if ok and action == "complete_work" and result.get("patch_id"):
            # Automatic pinning may give a published version another ID.
            ref = result["identity"]["source_reference"]
            src = next((p for p in patches.values() if p["source_reference"] == ref), None)
            patches.setdefault(
                result["patch_id"],
                dict(
                    author=result["author"],
                    source_reference=ref,
                    changed_paths=src["changed_paths"] if src else ws["paths"],
                ),
            )
        if action == "integrate_patch":
            pid = args["patch_id"]
            incoming = patches[pid]
            if incoming["author"] == actor or actor != "member_001":
                other_merges.append(
                    dict(
                        step=i,
                        actor=actor,
                        patch=pid,
                        author=incoming["author"],
                        ok=ok,
                        conflicts=result.get("conflict_count"),
                    )
                )
                continue
            conflict = result.get("conflict_count", 0)
            state = "text_conflict" if conflict else "merged"
            if not ok:
                err = outcomes[i - 1]["response"]["error"]["message"]
                rejection = outcomes[i - 1]["response"]["error"].get("rejection") or {}
                if (
                    rejection.get("code") == "structural_merge_conflict"
                    or "Conflicting structural" in err
                ):
                    state = "structural_conflict"
                elif "already included" in err:
                    state = "already_included"
                else:
                    raise ValueError(err)
            prior = next(
                (
                    p
                    for p in reversed(applied)
                    if p["author"] == incoming["author"]
                    and p["patch_id"] != pid
                    and set(p["changed_paths"]) & set(incoming["changed_paths"])
                ),
                None,
            )
            old_exact = False
            if prior:
                tree = read_source(ep, v)
                previous = read_source(ep, prior["source_reference"])
                old_exact = all(tree[k] == previous[k] for k in ("files", "entry_metadata"))
            merges.append(
                dict(
                    step=i,
                    patch=pid,
                    state=state,
                    signer_version=v["version_id"],
                    paths=incoming["changed_paths"],
                    prior_peer_patch=prior and prior["patch_id"],
                    signer_equals_prior_peer_tree=old_exact,
                )
            )
            if ok:
                applied.append(incoming)
    assert (
        len(workspaces) == 2
        and len(set.union(*workspaces.values())) == 2
        and all(len(w) == 1 for w in workspaces.values())
    )
    checks = raw["checks"]
    repeats = [
        (i + 1, j + 1)
        for j, z in enumerate(checks)
        for i, y in enumerate(checks[:j])
        if z["actor"] != y["actor"]
        and z["cases"]
        and y["cases"]
        and z["test_identity"] == y["test_identity"]
    ]
    msg = [
        dict(
            sent=m["sent"],
            sender=m["sender"],
            recipient=m["recipient"],
            first_text=m["first_full_text"],
            first_reference=m["first_reference"],
        )
        for m in raw["messages"]
    ]
    for m in msg:
        m["next_turn"] = next(
            (i for i, actor, *_ in steps if actor == m["recipient"] and i > m["sent"]), None
        )
    early = [(i, a) for i, a, _ in notes if i < min(first_peer.get(a, 99999), shares.get(a, 99999))]
    endpoints = read(base / "endpoints.json")
    return dict(
        task=raw["task"],
        arm=arm,
        code=raw["code"],
        delivery=raw["delivery"],
        termination=read(ep / "result.json")["termination"],
        empty=endpoints["code"]["empty"],
        patch_sha256=endpoints["code"]["patch"],
        worker_calls=len(steps),
        worker_tokens=dict(worker_tokens),
        tokens=raw["logical_tokens"],
        first_read=visits,
        first_incoming=first_peer,
        first_outgoing=shares,
        both_read_before_incoming=len(visits) == 2
        and all(i < first_peer.get(m, 99999) for m, i in visits.items()),
        notes=[i for i, _, _ in notes],
        before_exchange=early,
        notes_with_later_peer_turn=sorted(note_followup),
        tests=tests,
        cited_references=list({r["sequence"]: r for r in peer_checks}.values()),
        verbatim_note_match=sorted(notes_seen),
        messages=msg,
        shared_read_steps=duplicate_reads,
        shared_edit_paths={k: v for k, v in edits.items() if len(v) == 2},
        same_test_indices=repeats,
        early_shared_reads=sum(
            max(pair) < min(first_peer.values(), default=len(steps) + 1) for pair in duplicate_reads
        ),
        own_check_view_steps=own_checks,
        peer_check_view_steps=cited_checks,
        requirement_states=raw["request_requirement_states"],
        merges=merges,
        other_merges=other_merges,
        overlap_warnings=warnings,
        diagnostics=diagnostics,
        publications=raw["peer_publications"],
        post_conflict_requests=conflict_warnings,
        conflict_marker="+<<<<<<< working-copy" in (base / "locked.patch").read_text(),
    )


def read_source(ep, ref):
    directory = ep / "prepared/world/control/versions" / ref["object_id"] / ref["version_id"]
    (file,) = directory.glob("*.json")
    return read(file)


def summarize(rows):
    total = Counter()
    for r in rows:
        merges = r["merges"]
        total.update(
            dict(
                teams=1,
                worker_calls=r["worker_calls"],
                tokens=r["tokens"],
                code=int(r["code"]),
                delivery=int(r["delivery"]),
                both_early_reads=r["both_read_before_incoming"],
                notes=len(r["notes"]),
                early_note_workers=len(set(a for _, a in r["before_exchange"])),
                both_early_notes=len(set(a for _, a in r["before_exchange"])) == 2,
                shared_read_teams=bool(r["shared_read_steps"]),
                shared_reads=len(r["shared_read_steps"]),
                shared_edit_teams=bool(r["shared_edit_paths"]),
                same_test_teams=bool(r["same_test_indices"]),
                messages=len(r["messages"]),
                peer_check_view_teams=bool(r["peer_check_view_steps"]),
                merged_teams=any(p["signer_merge"] for p in r["publications"]),
                exact_peer_file_teams=any(
                    v["same_at_submission"] for p in r["publications"] for v in p["paths"].values()
                ),
                conflict_teams=any("conflict" in m["state"] for m in merges),
                unchanged_prior_conflict_teams=any(
                    "conflict" in m["state"] and m["signer_equals_prior_peer_tree"] for m in merges
                ),
            )
        )
    return dict(total)


if __name__ == "__main__":
    plan = read(DEST / "preregistration.json")
    rows = [inspect(GEN / f"Q-{a}" / iid, a) for iid in plan["pilot"] for a in "ABCD"]
    report = dict(
        summary={a: summarize([r for r in rows if r["arm"] == a]) for a in "ABCD"}, teams=rows
    )
    (DEST / "independence.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
