"""Small public observations derived from completed actions, never from model reasoning."""

from hashlib import sha256
import shlex


def search_miss(command, result):
    """Normalize identical searches despite changed success messages. Never run shell text."""
    if result.get("before") != result.get("after") or not isinstance(command, str):
        return None
    observations = result.get("initial_observation", [])
    if len(observations) != 1 or observations[0].get("terminal_busy"):
        return None
    if (
        observations[0].get("exit_code") != 1
        or (result.get("check") or {}).get("status") == "not_run"
    ):
        return None
    try:
        parts = shlex.split(command.strip().removeprefix("cd /testbed && "))
    except ValueError:
        return None
    if not parts or parts[0] not in ("grep", "rg") or any(p in parts for p in ("|", "||", ";")):
        return None
    if "&&" in parts:
        # Ignore a trailing success announcement, never attribute a different failing program.
        split = parts.index("&&")
        if parts[split + 1 : split + 2] != ["echo"] or "&&" in parts[split + 1 :]:
            return None
        parts = parts[:split]
    if len(parts) < 2:
        return None
    return dict(tool=parts[0], signature=sha256("\0".join(parts).encode()).hexdigest()[:16])


def observe(t, m, r):
    miss = r.get("search_miss")
    if not miss:
        return
    tree = t.current[m]
    action = t.last_action[m]
    recent = []
    for e in reversed(t.events[: action - 1]):
        if e["actor"] != m:
            continue
        if e["event_type"] in ("produced", "assigned", "artifact_review"):
            break
        if e["event_type"] != "action":
            continue
        if e["project_version"] != tree:
            break
        recent.append(e)
        if len(recent) >= 12:
            break
    t.events[action - 1]["search_miss"] = miss
    matching = [e for e in recent if e.get("search_miss") == miss]
    count = len(matching) + 1
    if count in (3, 8):
        other = next((e["event_id"] for e in recent if e.get("search_miss") != miss), None)
        t.emit(
            "repeated_no_progress",
            m,
            source=action,
            status="search_miss",
            **miss,
            count=count,
            sources=sorted([action] + [e["event_id"] for e in matching]),
            last_different_action=other,
        )


def review_state(t, m):
    tree = t.current["A"]
    state = dict(tree=tree, member_tree=t.current[m], status="no_candidate")
    if tree == t.task["base_tree"]:
        return state
    if t.current[m] == tree:
        return dict(state, status="matching_checkout")
    delivered = [
        (k, x)
        for k, x in t.messages.items()
        if x["author"] == "A" and x["recipient"] == m and x["tree"] == tree and x["patch"]
    ]
    if not delivered:
        return dict(state, status="not_received")
    fid, msg = next(((f, x) for f, x in delivered if x.get("file_seen")), delivered[-1])
    imports = [
        e
        for e in t.events
        if e["event_type"] == "review_import" and e["actor"] == m and e["target"] == fid
    ]
    status = imports[-1]["status"] if imports else "pending_import"
    return dict(state, status=status, finding=fid, attachment_presented=bool(msg.get("file_seen")))


def owner_versions(items, current):
    """One first candidate plus two recent distinct earlier trees, no grade-dependent ranking."""
    rows = {}
    for k, v in items.items():
        if k.startswith("V") and v["author"] == "A" and v["tree"] != current:
            rows[v["tree"]] = k
    keys = list(rows.values())
    return keys if len(keys) <= 3 else [keys[0], *keys[-2:]]


def summary(t, viewer=None):
    """Project cited results by version. A plain report never certifies its author's checkout."""
    owner = t.current["A"]
    stalls = {}
    issues = {}
    counted = {}
    distinct = {}
    for e in t.events:
        tag = e["event_type"]
        actor = e["actor"]
        if (
            viewer is not None
            and viewer != actor
            and not (tag == "artifact_review" and viewer in e.get("audience", []))
        ):
            continue
        tree = e["project_version"]
        if (
            tag == "repeated_no_progress"
            and t.current[actor] == tree
            and t.package.get(actor) == e["work_package"]
        ):
            stalls[actor] = dict(
                actor=actor,
                event=e["event_id"],
                tool=e["tool"],
                misses=e["count"],
                tree=tree,
                previous=e["last_different_action"],
                hint="Repeated search misses. Check pattern syntax and prior edits. Try a different observation.",
            )
        if tag == "action" and actor in stalls and e["event_id"] - stalls[actor]["event"] > 40:
            stalls.pop(actor)
        if tag not in ("check_result", "artifact_review"):
            continue
        result = e.get("result", e)
        target = result.get("test_target") if tag == "check_result" else result.get("target")
        status = result["status"]
        row = dict(
            event=e["event_id"],
            by=actor,
            tree=tree,
            target=target,
            status=status,
            cases=result.get("tests"),
            owner_current=tree == owner,
            **({"import_issue": result["import_issue"]} if result.get("import_issue") else {}),
        )
        if status in ("passed", "failed") and (result.get("tests") or 0) > 0:
            invocation = result.get("invocation")
            counted[tree, target or invocation, status] = row
            if invocation:
                distinct.setdefault(invocation, {})[status] = row
        elif status in (
            "probe_error",
            "invalid_target",
            "no_cases",
            "runner_error",
            "reported_failure",
            "timeout",
            "not_run",
        ) or result.get("load_failure"):
            key = (actor, tree, target, status)
            issues.pop(key, None)
            issues[key] = dict(
                row,
                exit_code=result.get("exit_code"),
                setup=result.get("load_failure"),
                probe=result.get("probe_failure"),
                available=result.get("available", []),
                finding=e["target"] if tag == "artifact_review" else None,
            )
    board = dict(
        blocked_attempts=list(issues.values())[-4:], repeat_alerts=list(stalls.values())[-4:]
    )
    # Keep unrelated peers' reports out of worker views. Only the owner and OSA
    # compare historical candidates, and only within this issue.
    if viewer not in ("A", None):
        return board
    # Compare same invocation only; different suites are never a contradiction.
    conflicts = [group for group in distinct.values() if len(group) > 1]
    if conflicts:
        board["contrasting_checks"] = conflicts[-3:]
    keys = owner_versions(t.registry["items"], owner)
    current = t.registry["latest"].get("A")
    if current:
        keys.append(current)
    versions = []
    for k in keys:
        item = t.registry["items"][k]
        tree = item["tree"]
        reports = {}
        for fid, msg in t.messages.items():
            if msg["recipient"] != "A" or msg["tree"] != tree or msg["author"] == "A":
                continue
            if viewer == "A" and not msg.get("seen"):
                continue
            if (
                not msg.get("report")
                and t.events[msg["sent"] - 1].get("mode") != "automatic_finish"
            ):
                continue
            # Keep the initial observation even if the last message is a sign-off.
            record = reports.setdefault(
                msg["author"],
                dict(
                    id=fid, by=msg["author"], claim=msg["claim"][:320], seen=bool(msg.get("seen"))
                ),
            )
            if record["id"] != fid:
                record["latest"] = dict(
                    id=fid, claim=msg["claim"][:220], seen=bool(msg.get("seen"))
                )
        versions.append(
            dict(
                id=k,
                tree=tree,
                current=tree == owner,
                files=list(item["files"])[:4],
                counted_checks=[r for (v, _, _), r in counted.items() if v == tree][-3:],
                claims_by_sender_checkout=list(reports.values())[-3:],
            )
        )
    if versions:
        board.update(
            candidates=versions,
            rule="Compare the same input and target. Report version means sender checkout only. A claim is not a counted test. Check incompatible verdicts against the issue, not a vote.",
        )
        if viewer == "A" and any(not x["current"] for x in versions):
            board["history"] = (
                "Earlier owner trees are local git objects. Inspect git diff OLD_TREE CURRENT_TREE -- path or git show OLD_TREE:path before deciding. Never assume newer is better."
            )
    return board
