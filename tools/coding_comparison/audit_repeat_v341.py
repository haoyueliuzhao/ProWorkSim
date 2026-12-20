"""Check actual tool schemas, referenced senders and recorded handoffs in the B8 repeat."""

from pathlib import Path
import json
import sys
import re
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "src")]
from flow_v341 import report, load
from repeat_v341 import ART, PROTOCOL, ORIGINAL
from native_v339 import write


def audit_wire(path, plan, arm):
    folder = path / "generation" / arm / plan["jobs"][0][0]
    events = load(folder / "timeline.json")
    sent = {e["finding"]: e for e in events if e["event_type"] == "send"}
    assert sent["F6"]["actor"] == "B" and sent["F6"]["target"] == "D"
    counts = Counter()
    issues = []
    requests = []
    tool_feedback = {}
    deliveries = []
    for e in events:
        if e["event_type"] == "tree_match":
            action = events[e["action"] - 1]
            for rid in action.get("requests", []):
                deliveries.append((rid, e))
    proofs = []
    for f in sorted(folder.glob("calls/*/*/request.json")):
        wire = load(f)
        member = f.parents[1].name
        assert (
            wire["seed"] == plan["seed"]
            and wire["model"] == plan["model"]
            and wire["chat_template_kwargs"]["enable_thinking"]
        )
        if not wire.get("tools"):
            counts["non_action"] += 1
            continue
        for msg in wire["messages"]:
            if msg.get("role") == "tool" and msg.get("tool_call_id"):
                text = str(msg["content"])
                if "Error validating tool 'share'" in text:
                    status = "invalid_schema"
                elif "No delivery." in text:
                    status = "rejected"
                elif "Queued for " in text:
                    status = "queued"
                elif "[Command finished with exit code 0]" in text:
                    status = "exit_zero"
                else:
                    continue
                tool_feedback[(member, msg["tool_call_id"])] = status
        ctx = wire["messages"][-1]["content"]
        assert ctx.startswith("CURRENT ORGANIZATION")
        view = json.loads(ctx.split("\n")[2])
        assert view["you"] == member
        schema = {
            t["function"]["name"]: t["function"]["parameters"]["properties"] for t in wire["tools"]
        }
        allowed = schema.get("share", {}).get("recipient", {}).get("enum", [])
        options = schema.get("share", {}).get("reply_to", {}).get("enum", [])
        counts["worker_requests"] += 1
        counts["requests_" + member] += 1
        counts["with_reply_options"] += bool(options)
        counts["f6_todo"] += "F6" in view["pending_handoffs"]
        counts["f6_in_current_view"] += bool(re.search(r"\bF6\b", ctx))
        counts["f6_option"] += "F6" in options
        counts["wrong_options"] += sum(
            sent[id]["target"] != member or sent[id]["actor"] not in allowed for id in options
        )
        counts["roster_mismatch"] += set(allowed) != set(view["direct"])
        ans = load(f.with_name("response.json"))
        for call in ans["choices"][0]["message"].get("tool_calls") or []:
            fn = call["function"]
            try:
                arg = json.loads(fn["arguments"])
            except (TypeError, ValueError):
                counts["parse_error"] += 1
                continue
            if not isinstance(arg, dict):
                continue
            if fn["name"] == "terminal":
                cmd = arg.get("command") or ""
                for rid, e in deliveries:
                    if rid != ans["id"]:
                        continue
                    snap = next(
                        (
                            s
                            for s in events
                            if s["event_type"] == "private_snapshot"
                            and s["event_id"] > e["event_id"]
                            and s["actor"] == member
                            and s["project_version"] == e["project_version"]
                        ),
                        None,
                    )
                    if not snap:
                        continue
                    from proworksim_coding.application import applied_snapshot
                    from hashlib import sha256

                    digest = snap["digest"]
                    assert (
                        sha256((folder / "patches" / (digest + ".diff")).read_bytes()).hexdigest()
                        == digest
                    )
                    follow = " && git diff --stat"
                    if applied_snapshot(cmd.strip().removesuffix(follow)) == digest:
                        proofs.append(
                            dict(
                                member=member,
                                request=rid,
                                tool_id=call["id"],
                                fid=e["target"],
                                tree=e["project_version"],
                                digest=digest,
                                followed_by_stat=cmd.strip().endswith(follow),
                            )
                        )

                counts["f6_lookup"] += bool(re.search(r"(?i)\bf6\b", cmd))
                counts["patch_apply_with_redirect"] += bool(
                    re.search(r"git apply (?:-- )?/tmp/pws-share-\S+\.patch 2>&1$", cmd.strip())
                )
            if fn["name"] != "share":
                continue
            counts["share_attempts"] += 1
            dest = arg.get("recipient") or (allowed[0] if len(allowed) == 1 else "")
            ref = arg.get("reply_to")
            if ref:
                counts["reply_attempts"] += 1
                counts["wrong_reference_attempts"] += (
                    ref not in options or sent[ref]["actor"] != dest
                )
            counts["bad_recipient"] += dest not in allowed
            extras = sorted(set(arg) - set(schema.get("share", {})))
            if extras:
                counts["share_extra_fields"] += 1
            if (
                extras
                or dest not in allowed
                or (ref and (ref not in options or sent[ref]["actor"] != dest))
            ):
                issues.append(
                    dict(
                        request=ans["id"],
                        member=member,
                        recipient=dest,
                        ref=ref,
                        extra_fields=extras,
                        tool_id=call["id"],
                    )
                )
        requests.append(ans["id"])
    assert len(set(requests)) == len(requests)
    for x in issues + proofs:
        x["observed_feedback"] = tool_feedback.get((x["member"], x["tool_id"]), "unknown")
    return dict(counts=counts, invalid_attempts=issues, matching_patch_operations=proofs)


def audit():
    plan = load(PROTOCOL)
    old = load(ORIGINAL)
    assert all(
        plan[x] == old[x]
        for x in ("identity", "point", "operation", "order", "remaining_each", "model", "revision")
    )
    result = {}
    for name, protocol, root, p in (
        ("original", ORIGINAL, ROOT / "runs/local-v341p", old),
        ("repeat", PROTOCOL, ROOT / "runs/local-v341r1", plan),
    ):
        result[name] = {}
        progress = list(map(json.loads, (root / "progress.jsonl").read_text().splitlines()))
        assert progress[-1]["event"] == "finished"
        for _, arm in plan["jobs"]:
            d = report(arm, protocol=protocol, work=root)
            times = {e["event"]: e["time"] for e in progress if e.get("arm") == arm}
            d.update(
                seed=p["seed"],
                seconds=round(times["generate_end"] - times["generate"], 2),
                wire=audit_wire(root, p, arm),
            )
            assert d["usage"]["tokens"] == d["terminal"]["tokens"] <= plan["remaining_each"]
            result[name][arm] = d
    return result


if __name__ == "__main__":
    result = audit()
    write(ART / "audit.json", result)
    for label, arms in result.items():
        for arm, d in arms.items():
            print(label, arm, d["usage"], d["official"], d["wire"], d["peer_returns"])
