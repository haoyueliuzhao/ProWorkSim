"""v360. Share bounded incident facts, preserve SDK sessions and the team meter."""

from collections import defaultdict
import re

from .reliability import TURN

POLICY = """Execution incidents are observations, not evidence of a wrong solution. Same dependency across members may block both: avoid repeating an unavailable run, use a different source of evidence or transfer implementation. An SDK stall pauses the owner; A can resume and remains the final integrator. With REVISE responsibility=implement, B takes primary responsibility for a patch; A integrates and checks it. Use investigate for independent diagnosis. Choose one action only. Do not infer recovery from reassignment."""
RESUME = """The SDK paused a repeated action/error pattern. Your checkout and received work are intact. Resume with one valid tool call and its required arguments. Switch approach if execution is blocked. Check your current assignment and any partner patch. Do not repeat empty tool calls."""
IMPLEMENT = """You now lead implementation. Produce a focused repair in your own checkout. Share the patch with A using attach_patch=true and state test limits. If blocked, send the actual blocker. A retains integration and submission."""
INTEGRATE = """B currently leads implementation. You own integration and submission. Independently check the issue and acceptance conditions, inspect incoming work and integrate useful changes. Avoid duplicate work. You may still repair or finish if necessary."""


def dependency(obs):
    """Extract identifiers, never forward arbitrary output, paths or a full traceback."""
    if obs.get("tool") != "terminal" or obs.get("exit_code") in (0, None, -1):
        return None
    text = obs.get("output_tail") or obs.get("output", "")
    if "Traceback (most recent call last)" not in text + obs.get("output", ""):
        return None
    hits = re.findall(
        r"(?m)^(?:ModuleNotFoundError: No module named ['\"]([\w.]+)['\"]|ImportError: [^\r\n]{1,150}?requires (?:the )?([\w.-]+) [Pp]ython package\b)",
        text,
    )
    if hits:
        return (hits[-1][0] or hits[-1][1])[:96]


def load_incidents(result):
    """One observation per target and cause per action, retaining both tested versions."""
    seen = {}
    for check in [
        *result.get("earlier_public_checks", []),
        result.get("check"),
        *result.get("artifact_reviews", []),
    ]:
        if not check:
            continue
        for role, run in (("baseline", check.get("reference") or {}), ("checked", check)):
            failure = run.get("load_failure")
            if not failure:
                continue
            key = (
                check.get("invocation"),
                check.get("tree"),
                (check.get("reference") or {}).get("tree"),
                check.get("target") or check.get("runner", "unknown"),
                failure["error"],
                failure.get("module"),
            )
            detail = seen.setdefault(
                key,
                dict(
                    **failure,
                    test_target=(check.get("target") or check.get("runner", "unknown"))[:220],
                    invocation=check.get("invocation"),
                    versions={},
                ),
            )
            detail["versions"][role] = run["tree"]
    return list(seen.values())


def recent_setup(events):
    return [
        dict(event=e["event_id"], member=e["actor"], **e["public_test"])
        for e in events
        if e.get("public_test") and e["event_type"] == "execution_incident"
    ][-3:]


def record(t, m, r):
    if t.task.get("product_review") or t.task.get("pool"):
        for failure in load_incidents(r):
            module = failure.get("module")
            t.emit(
                "execution_incident",
                m,
                source=t.last_action[m],
                status="dependency" if module else "test_setup",
                tree=failure["versions"].get("checked") or failure["versions"]["baseline"],
                public_test=failure,
                **({"module": module} if module else {}),
            )

    reported = {
        e.get("module")
        for e in t.events
        if e["event_type"] == "execution_incident" and e["source_event"] == t.last_action[m]
    }
    for module in sorted(
        set(filter(None, map(dependency, r.get("initial_observation", [])))) - reported
    ):
        t.emit(
            "execution_incident",
            m,
            source=t.last_action[m],
            status="dependency",
            tree=r["before"],
            module=module,
        )
    if r["status"] == "stuck" and not r.get("final_choice"):
        t.emit(
            "execution_incident",
            m,
            source=t.last_action[m],
            status="sdk_stuck",
            tree=r["after"],
            **r.get("stall_detail", {}),
        )


def groups(events):
    groups = defaultdict(list)
    for e in events:
        if e["event_type"] == "execution_incident" and e["status"] == "dependency":
            groups[e["module"]].append(e)
    return [
        dict(
            module=name,
            count=len(rows),
            members=sorted({x["actor"] for x in rows}),
            last_event=rows[-1]["event_id"],
            sources=[x["source_event"] for x in rows[-4:]],
        )
        for name, rows in groups.items()
    ]


def signals(t, add):
    for group in groups(t.events):
        if group["count"] >= 2:
            # Remind at 2,4,8... occurrences, independent of command spelling or agent.
            add(
                t.events[group["last_event"] - 1],
                "dependency_block",
                group["module"],
                group["count"].bit_length(),
                **group,
            )
    for e in t.events:
        if e["event_type"] == "execution_incident" and e.get("public_test"):
            detail = e["public_test"]
            add(
                e,
                "test_setup",
                detail["invocation"],
                sorted(detail["versions"].items()),
                detail["error"],
                detail.get("module"),
                member=e["actor"],
                **detail,
            )
        if e["event_type"] == "execution_incident" and e["status"] == "sdk_stuck":
            add(
                e,
                "sdk_stuck",
                e["event_id"],
                member=e["actor"],
                tools=e.get("requested_tools", []),
                empty_arguments=e.get("empty_arguments", 0),
            )


def resume_owner(t, r, remaining, notices):
    if r["status"] != "stuck" or r.get("final_choice") or remaining <= 2 * TURN:
        return False
    # Never unbound a stuck session by changing the tree or assignment id.
    if sum(e["event_type"] == "owner_recovery" for e in t.events) >= 2:
        return False
    t.emit(
        "owner_recovery",
        "A",
        source=t.last_action["A"],
        tree=t.current["A"],
        remaining=remaining,
        status="resume_requested",
    )
    notices["A"] = RESUME
    t.queue.clear()
    return True


def recovery(events):
    """Offer the supported public path until a counted test supersedes the setup problem."""
    for e in reversed(events):
        if e["event_type"] == "execution_incident" and e["status"] in ("dependency", "test_setup"):
            if e.get("module"):
                return "Import failed. Inspect the runner environment and module path. Use installed dependencies. Compare with baseline before blaming product code."
            return "Test launch blocked. Drop custom settings and shell pipelines. Use public_test mode=find with a keyword then mode=compare with one exact returned target. A setup error gives no verdict. Continue source work if still blocked."
        if e["event_type"] in ("check_result", "artifact_review"):
            r = e.get("result", e)
            from .evidence import check_feedback
            if r.get("load_failure") or r.get("status") in ("no_cases", "timeout") or (r.get("reference") or {}).get("load_failure"):
                return check_feedback(r)["note"]
            if r["status"] in ("passed", "failed") and r.get("tests"):
                break
            if r["status"] in (
                "runner_error",
                "probe_error",
                "invalid_target",
                "no_cases",
                "not_run",
            ):
                return "No usable test result. Use public_test mode=find to discover a real test and mode=compare on one listed target. Omit settings overrides and shell pipes. For a peer version include its exact finding ID."
