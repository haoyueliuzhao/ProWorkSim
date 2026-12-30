"""Projection over existing events; no extra approval, worker or chat round."""


def snapshot(t, member, key):
    """Preserve all observation pointers. Only bounded public metadata may enter a request."""
    events = [e for e in t.events if e["actor"] == member and e["work_package"] == key]
    evidence = [
        e
        for e in events
        if e["event_type"]
        in (
            "check_result",
            "artifact_review",
            "terminal_test",
            "independent_inspection",
            "execution_incident",
        )
    ]
    reports = [
        f
        for f, x in t.messages.items()
        if x["package"] == key and x["author"] == member and x["recipient"] == "A"
    ]
    artifacts = [
        i for i, x in t.registry["items"].items() if x["author"] == member and x["package"] == key
    ]
    return dict(
        member=member,
        assignment=key,
        recipient="A",
        tree=t.current[member],
        observations=[e["event_id"] for e in evidence],
        findings=reports,
        artifacts=artifacts,
    )


def preview(t):
    out = []
    for member, key in t.package.items():
        if member == "A" or member in t.parked:
            continue
        row = snapshot(t, member, key)
        if not (row["observations"] or row["findings"] or row["artifacts"]):
            continue
        out.append(
            dict(
                member=member,
                assignment=key,
                last_receipt=next(
                    (
                        n
                        for n in reversed(row["observations"])
                        if t.events[n - 1]["event_type"] in ("check_result", "artifact_review")
                    ),
                    None,
                ),
                unseen=[f for f in row["findings"] if not t.messages[f].get("seen")][-3:],
                latest_artifact=(row["artifacts"] or [None])[-1],
            )
        )
    return out


def preserve(t, m, key, reason):
    row = snapshot(t, m, key)
    t.emit(
        "handoff_saved",
        m,
        "A",
        package=key,
        tree=row["tree"],
        reason=reason,
        record=row,
        status="retained"
        if any(row[k] for k in ("observations", "findings", "artifacts"))
        else "empty",
    )


def receipts(t):
    """Only surface new, version-bound public checks. Never inject private notes or raw logs."""
    already = set()
    result = []
    for e in t.events:
        if e["event_type"] == "context_presented" and e["actor"] == "A":
            already.update(e.get("visible_evidence_ids", []))
    for e in reversed(t.events):
        if len(result) >= 3:
            break
        if e["actor"] == "A" or e["event_type"] not in ("check_result", "artifact_review"):
            continue
        n = e["event_id"]
        if "E" + str(n) in already:
            continue
        row = e.get("result", e)
        if row.get("tree", e["project_version"]) != e["project_version"]:
            continue
        if (
            not row.get("tests")
            or row.get("status") not in ("passed", "failed")
            or row.get("import_issue")
            or row.get("load_failure")
        ):
            continue
        target = row.get("test_target") or row.get("target") or row.get("invocation")
        if not target:
            continue
        result.append(
            dict(
                event=n,
                author=e["actor"],
                assignment=e["work_package"],
                tree=e["project_version"],
                same_as_owner=e["project_version"] == t.current["A"],
                target=target,
                status=row["status"],
                cases=row["tests"],
                scope="Selected check only. No automatic adoption.",
            )
        )
    return result[::-1]


def close(t):
    """Seal a disposition per item at owner exit, never infer use from presentation."""
    seen = {}
    for e in t.events:
        if e["event_type"] == "context_presented" and e["actor"] == "A":
            for k in e.get("visible_evidence_ids", []) + e.get("mail", []):
                seen.setdefault(k, e["event_id"])
    for e in list(t.events):
        if e["event_type"] != "handoff_saved":
            continue
        row = e["record"]

        def disposition(k):
            f = t.messages.get(k, {})
            if f.get("applied"):
                return "applied"
            return "presented_use_unknown" if k in seen else "not_presented"

        items = {
            k: disposition(k) for k in row["findings"] + ["E" + str(n) for n in row["observations"]]
        }
        for i in row["artifacts"]:
            links = [f for f in row["findings"] if t.messages[f].get("artifact") == i]
            items[i] = (
                "applied"
                if any(items[k] == "applied" for k in links)
                else "presented_use_unknown"
                if any(k in seen for k in links)
                else "retained_without_presentation"
            )
        t.emit(
            "handoff_at_exit",
            row["member"],
            "A",
            source=e["event_id"],
            tree=row["tree"],
            package=row["assignment"],
            status="closed_record",
            items=items,
        )


def terminal_receipt(actor, command, result):
    """Trace a shell test attempt. Never infer an isolated paired comparison from a shell."""
    import hashlib, re

    if not isinstance(command, str) or not re.search(
        r"(?:^|[;&|\n]\s*|\s)(?:(?:go|make)\s+test\b|(?:npm|yarn|pnpm)\s+(?:run\s+)?test\b|pytest\b|jest\b|python[.\d]*\s+-m\s+(?:pytest|unittest)\b)",
        command,
    ):
        return None
    obs = result["initial_observation"][0]
    check = result.get("check") or {}
    code = obs.get("exit_code")
    status = "exit_only" if not check.get("tests") else check.get("status", "unconfirmed")
    if obs.get("terminal_busy") or code is None:
        status = "unconfirmed"
    if result["before"] != result["after"]:
        status = "workspace_changed"
    return dict(
        snapshot_id=result["before"],
        baseline_id=actor.base_tree,
        image=actor.image,
        environment_hash=hashlib.sha256((actor.image + "|interactive-shell").encode()).hexdigest(),
        input_hash=hashlib.sha256(command.encode()).hexdigest(),
        target_hint=command[:220],
        collected_cases=check.get("tests") or None,
        status=status,
        exit_code=code,
        paired=False,
    )
