"""Read-only audit of closed v338 runs. Emit counts and receipt IDs, no private thoughts."""

from collections import Counter
from hashlib import sha256
from functools import lru_cache
from tokenizers import Tokenizer
import json

from audit_v338 import ROOT, row, user_text
from report_native_trial import lines, read

ART = ROOT / "artifacts/local-v338"
WORK = ROOT / "runs/local-v338"


TOKENIZER_PATH = WORK.resolve().parent / "Q/tokenizer.json"


@lru_cache(maxsize=1)
def tokenizer():
    return Tokenizer.from_file(str(TOKENIZER_PATH))


def estimated(text):
    return len(tokenizer().encode(text, add_special_tokens=False).ids)


def receipt_text(m):
    payload = m.get("content")
    if isinstance(payload, str):
        return payload
    return " ".join(p.get("text", "") for p in payload or [] if isinstance(p, dict))


def audit_branch(r):
    base = WORK / "generation" / r["arm"] / r["task"]
    events = list(lines(base / "events.jsonl"))
    steps = [e for e in events if e["kind"] == "step"]
    end = read(base / "terminal.json")
    sends = {e["id"]: e for e in events if e["kind"] == "share"}
    timeline = {e["response"]: e for e in r["trace_index"]}
    counts = Counter()
    costs = Counter()
    charged = Counter()
    seen = Counter()
    replies = {}
    attempts = []
    estimates = Counter()
    tool_summary = Counter()
    for p in base.glob("calls/*/*/response.json"):
        rsp = read(p)
        req = read(p.with_name("request.json"))
        usage = rsp["usage"]
        member = p.parents[1].name
        calls = [t["function"]["name"] for t in req.get("tools", [])]
        kind = "brief" if calls == ["record_analysis"] else ("worker" if calls else "condenser")
        counts[kind] += 1
        costs[kind] += usage["total_tokens"]
        charged[member] += usage["total_tokens"]
        for m in req["messages"]:
            if m["role"] == "tool" and m.get("tool_call_id"):
                replies.setdefault((member, m["tool_call_id"]), receipt_text(m))
        if kind != "worker":
            continue
        step = timeline[rsp["id"]]
        for msg in req["messages"]:
            content = receipt_text(msg)
            if msg["role"] == "user":
                if content.startswith("[Finding "):
                    estimates["received_input"] += estimated(content)
                if content.startswith("Your own provisional starting note"):
                    estimates["private_note_replay"] += estimated(content)
            if msg["role"] == "assistant":
                for hist in msg.get("tool_calls") or []:
                    if hist["function"]["name"] == "share":
                        estimates["sender_replay"] += estimated(hist["function"]["arguments"])
            if msg["role"] == "tool" and content.startswith(
                ("Queued for ", "No delivery. Choose one of", "Error validating tool 'share'")
            ):
                estimates["receipt_input"] += estimated(content)
        seen["worker_requests_with_peer_header"] += bool(step["visible"])
        if step["visible"]:
            seen["header_appearances"] += len(step["visible"])
        for item in rsp["choices"][0]["message"].get("tool_calls") or []:
            fn = item["function"]
            tool_summary[fn["name"]] += 1
            if fn["name"] != "share":
                continue
            estimates["sender_output"] += estimated(fn["arguments"])
            args = json.loads(fn["arguments"])
            identity = any(f"You are {member}." in s for s in user_text(req["messages"]))
            attempts.append(
                dict(
                    author=member,
                    step=step["step"],
                    call_id=item["id"],
                    target=args.get("recipient"),
                    body_sha256=sha256(args.get("message", "").encode()).hexdigest(),
                    identity_in_user_text=identity,
                    wrong_keys=sorted(
                        set(args)
                        - {
                            "message",
                            "recipient",
                            "attach_patch",
                            "alternative",
                            "confidence",
                            "requirement",
                            "reply_to",
                            "disposition",
                            "security_risk",
                            "summary",
                            "evidence",
                        }
                    ),
                )
            )
    ids = list(sends)
    for a in sorted(attempts, key=lambda x: x["step"]):
        t = replies.get((a["author"], a.pop("call_id")), "")
        if t.startswith("Queued for "):
            a["result"] = "queued"
            matching = [
                f
                for f in ids
                if sends[f]["mode"] == "explicit"
                and sends[f]["author"] == a["author"]
                and sends[f]["recipient"] == a["target"]
                and sha256(sends[f]["message"].encode()).hexdigest() == a["body_sha256"]
            ]
            fid = matching[0]
            ids.remove(fid)
            a["finding"] = fid
        elif "Error validating tool" in t:
            a["result"] = "schema"
        elif "No delivery." in t:
            a["result"] = "no_peer" if "one of []" in t else "wrong_recipient"
        else:
            raise RuntimeError(f"Unclassified receipt {a}")
    assert all(sends[f]["mode"] == "automatic_finish" for f in ids)
    assert sum(costs.values()) == end["tokens"] == r["usage"]["total"]
    assert counts["worker"] == len(timeline)
    endpoint = read(WORK / "scores" / r["arm"] / r["task"] / "score.json")
    assert type(endpoint["resolved"]) is bool
    state = {}
    for member in charged:
        changes = [
            (i, x["used"])
            for i, x in enumerate(steps, 1)
            if x["member"] == member and x["before"] != x["after"]
        ]
        laststep = next(x for x in reversed(steps) if x["member"] == member)
        state[member] = dict(
            tree_changes=len(changes),
            first_tree_change=changes[0] if changes else None,
            last_tree_change=changes[-1] if changes else None,
            last_status=laststep["status"],
            base_at_last_step=laststep["after"] == events[0]["tree"],
        )
    # Retrospective compare by tree, including temporary reversions. This is
    # not a stopping rule. Both workers may be billed in the same round.
    first = (
        next(
            (
                (i, s["used"])
                for i, s in enumerate(steps, 1)
                if s["member"] == "A" and s["after"] == end["tree"]
            ),
            None,
        )
        if end["tree"] != events[0]["tree"]
        else None
    )
    reports = []
    for fid, m in r["findings"].items():
        body_input = m["complete_body_input"]
        record = sends[fid]
        size = (base / "patches" / (m["digest"] + ".diff")).stat().st_size if m["digest"] else None
        reports.append(
            dict(
                id=fid,
                mode=m["mode"],
                author=m["producer"],
                to=m["recipient"],
                used_when_sent=record["used"],
                first_full_input_step=timeline[body_input]["step"] if body_input else None,
                received=m["sdk_received"],
                fields=sorted(m["reported"]),
                patch_bytes=size,
                tree=record["tree"],
                patch=m["digest"],
                matches_nonempty_final_patch=bool(size and end["digest"] == m["digest"]),
            )
        )
    patch = base / "prediction.json"
    diff = read(patch)["model_patch"]
    assert sha256(diff.encode("utf-8", "surrogateescape")).hexdigest() == end["digest"]
    return dict(
        task=r["task"],
        arm=r["arm"],
        code=r["resolved"],
        correct_delivery=r["correct_finish"],
        termination=r["termination"],
        score_reason=endpoint["reason"],
        official_tests=r["tests"],
        final_digest=end["digest"],
        files=[s.split(" b/", 1)[-1] for s in diff.splitlines() if s.startswith("diff --git ")],
        usage=r["usage"],
        calls_by_type=counts,
        usage_by_type=costs,
        usage_by_member=charged,
        member_state=state,
        first_final_tree=first,
        team_tokens_after_first_final_tree=end["tokens"] - first[1] if first else None,
        private_notes=r["independent"],
        attempts=sorted(attempts, key=lambda x: x["step"]),
        exposure=seen,
        tool_requests=tool_summary,
        estimated_text=estimates,
        findings=reports,
        send_outcomes=Counter(a["result"] for a in attempts),
    )


def aggregate(rows):
    output = {}
    for key in (
        "usage",
        "usage_by_type",
        "usage_by_member",
        "calls_by_type",
        "send_outcomes",
        "exposure",
        "tool_requests",
        "estimated_text",
    ):
        output[key] = dict(sum((Counter(r[key]) for r in rows), Counter()))
    notes = [n for r in rows for n in r["private_notes"]]
    msgs = [f for r in rows for f in r["findings"] if f["mode"] == "explicit"]
    output.update(
        tasks=len(rows),
        code=sum(r["code"] for r in rows),
        delivery=sum(r["correct_delivery"] for r in rows),
        budget=sum(r["termination"] == "budget" for r in rows),
        empty=sum(r["score_reason"] == "empty_candidate" for r in rows),
        notes=len(notes),
        briefs_with_tool_record=sum(bool(n["observations"]) for n in notes),
        note_in_own_input=sum(bool(n["first_private_input"]) for n in notes),
        note_in_partner_input=sum(n["private_copy_in_peer_input"] for n in notes),
        attempted=len([a for r in rows for a in r["attempts"]]),
        active_shares=len(msgs),
        author=Counter(f["author"] for f in msgs),
        body_seen=sum(bool(f["first_full_input_step"]) for f in msgs),
        filled_fields=Counter(k for f in msgs for k in f["fields"]),
    )
    return output


def main():
    plan = read(ART / "protocol.json")
    progress = {(x["task"], x["arm"]): x for x in lines(WORK / "progress.jsonl")}
    rows = [
        audit_branch(row(WORK, t, a, progress[t, a])) for t in plan["tasks"] for a in plan["arms"]
    ]
    groups = {a: aggregate([r for r in rows if r["arm"] == a]) for a in plan["arms"]}
    print(
        json.dumps(
            dict(
                tokenizer_sha256=sha256(TOKENIZER_PATH.read_bytes()).hexdigest(),
                protocol_sha256=sha256((ART / "protocol.json").read_bytes()).hexdigest(),
                step_reference="1-based controller step within task and arm, in log order. One parallel round may have two steps. Token counter shared across the team.",
                groups=groups,
                branches=rows,
            ),
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
