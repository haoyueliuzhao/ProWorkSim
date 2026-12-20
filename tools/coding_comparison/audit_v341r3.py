"""Audit real worker requests and match observations to versions and the exported result."""

from collections import Counter
import json
import re

from audit_repeat_v341 import audit_wire
from audit_v341r2 import inspect
from flow_v341 import load, report
from retest_v341r3 import ART, PREVIOUS, PROTOCOL, ROOT, write


def requests(folder, plan, lead):
    totals = Counter()
    by_request = {}
    receipts = {}
    runner_calls = {}
    for res in sorted(folder.glob("calls/*/*/response.json")):
        ans = load(res)
        wire = load(res.with_name("request.json"))
        m = res.parents[1].name
        for field in ("prompt_tokens", "completion_tokens"):
            totals[field] += ans["usage"][field]
        if not wire.get("tools"):
            continue
        for item in wire["messages"]:
            if item["role"] == "tool" and item.get("tool_call_id"):
                receipts[(m, item["tool_call_id"])] = str(item["content"])
        local, org = wire["messages"][-2:]
        assert local["content"].startswith("LOCAL WORKSPACE\n")
        material = json.loads(local["content"].split("\n", 1)[1])
        state = json.loads(org["content"].split("\n")[2])
        assert state["current_tree"] == material["checkout_tree"]
        timing = state["coordination"]
        patch = material.get("received_patches", {}).get("F8", {})
        stats = dict(member=m, local=material["checkout_tree"], candidate=timing["candidate"])
        totals["action_requests"] += 1
        totals["with_public_entry"] += material.get("public_tests") == plan["public_launcher"]
        if m != lead:
            totals["reviewer_requests"] += 1
            totals["reviewer_with_F8_file"] += bool(patch.get("file"))
            totals["reviewer_on_F8"] += bool(patch.get("matches_checkout"))
        if timing.get("priority"):
            stats["priority"] = timing["priority"]["finding"]
        if m == lead:
            stats["peer_reports"] = list(timing.get("peer_reports", {}))
            stats["visible_checks"] = [
                c["event"] for entries in timing["candidate_checks"].values() for c in entries
            ]
        for call in ans["choices"][0]["message"].get("tool_calls") or []:
            fn = call["function"]
            if fn["name"] != "terminal":
                continue
            try:
                arg = json.loads(fn["arguments"])
            except (ValueError, TypeError):
                continue
            cmd = arg.get("command") if isinstance(arg, dict) else None
            if isinstance(cmd, str) and re.search(r"(?:^|[ /])tests/runtests[.]py\b", cmd):
                runner_calls[m, call["id"]] = (stats, cmd)
        by_request[ans["id"]] = stats
    for key, (stats, cmd) in runner_calls.items():
        # These categories describe feedback in later worker inputs only.
        text = receipts.get(key, "")
        if not text:
            state = "not_seen_in_followup"
        elif "The command timed out after" in text:
            state = "timeout"
        elif "unittest.loader._FailedTest" in text:
            state = "unresolved_label"
        elif "Ran 0 tests" in text:
            state = "empty"
        elif "RuntimeError:" in text:
            state = "runtime_error"
        elif re.search(r"Ran [1-9]\d* tests?", text):
            state = "nonempty_summary"
        else:
            state = "other_output"
        stats.setdefault("public_runner", []).append(dict(command=cmd, feedback=state))
        totals[state] += 1
        totals["with_pipe"] += "|" in cmd
    return totals, by_request


def trace(folder, plan):
    raw = load(folder / "timeline.json")
    cut = next(e for e in raw if e["event_type"] == "resume")
    lead = cut["target"]
    totals, wires = requests(folder, plan, lead)
    observations = []
    actions = []
    for e in raw[cut["event_id"] :]:
        k = e["event_type"]
        if k == "action":
            for token in e["requests"]:
                if token in wires:
                    actions.append(
                        dict(
                            event=e["event_id"],
                            tools=e["tools"],
                            exit_codes=e["exit_codes"],
                            **wires[token],
                        )
                    )
        elif k in (
            "check_result",
            "send",
            "presented",
            "feedback_priority",
            "verified",
            "finish_window",
            "unresolved_at_export",
            "export",
            "tree_match",
            "reported_reply",
            "private_snapshot",
        ):
            observations.append(
                {
                    key: val
                    for key, val in e.items()
                    if key
                    not in (
                        "event_time",
                        "observed_time",
                        "effective_time",
                        "work_package",
                        "organization_version",
                    )
                }
            )
    return dict(totals=totals, actions=actions, observations=observations)


def main():
    plan = load(PROTOCOL)
    old = load(PREVIOUS)
    assert all(
        plan[k] == old[k]
        for k in (
            "identity",
            "remaining_each",
            "order",
            "model",
            "revision",
            "operation",
            "seed",
            "jobs",
        )
    )
    work = ROOT / "runs" / plan["run"]
    log = [json.loads(s) for s in (work / "progress.jsonl").read_text().splitlines()]
    assert log[-1]["event"] == "finished"
    data = {}
    for iid, arm in plan["jobs"]:
        path = work / "generation" / arm / iid
        result = report(arm, protocol=PROTOCOL, work=work)
        times = {e["event"]: e["time"] for e in log if e.get("arm") == arm}
        result.update(
            generation_seconds=round(times["generate_end"] - times["generate"], 2),
            wire=audit_wire(work, plan, arm),
            diagnostic=inspect(path, plan["seed"]),
            trace=trace(path, plan),
        )
        previous = load(PREVIOUS.parent / "audit.json")["after"][arm]
        result["previous"] = dict(
            tokens=previous["usage"]["tokens"],
            official=previous["official"],
            unchanged_export=previous["terminal"]["digest"] == result["terminal"]["digest"],
        )
        totals = result["trace"]["totals"]
        assert (
            totals["prompt_tokens"] + totals["completion_tokens"]
            == result["terminal"]["tokens"]
            <= plan["remaining_each"]
        )
        assert result["token_gap"] == 0
        data[arm] = result
        print(
            arm,
            totals,
            result["official"],
            result["correct_delivery"],
            result["terminal"],
            result["previous"],
        )
    write(ART / "online-audit.json", data)


if __name__ == "__main__":
    main()
