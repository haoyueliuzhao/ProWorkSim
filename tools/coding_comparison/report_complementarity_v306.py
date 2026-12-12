"""Offline measurements. Never infer test execution, receipt or adoption from a tool request."""

from collections import Counter, defaultdict
import json
import hashlib
from report_v303 import ROOT, read, summarize

DEST = ROOT / "artifacts/osa-role-v306"
READ = ("read_file", "search_file", "search_repository", "list_files")
SHARE = ("send_message", "handoff_patch", "integrate_patch", "fix_patch", "submit_integration")


def trace(ep):
    calls, events, first_peer = {}, [], {}
    probes, changed, seen = defaultdict(list), defaultdict(set), Counter()
    failed, tested, targets = Counter(), set(), set()
    sent = []
    step = 0
    for line in (ep / "runtime/experience.jsonl").open():
        e = json.loads(line)
        p = e["payload"]
        if e["kind"] == "model_response":
            for choice in p["response"].get("choices", []):
                for t in choice["message"].get("tool_calls") or []:
                    calls[p["call_id"], t["id"]] = t["function"]
        if e["kind"] != "model_tool_result":
            continue
        step += 1
        actor = e["worker_id"]
        f = calls.get((p["call_id"], p["model_tool_call_id"]), {})
        op = f.get("name", "unknown")
        w = p.get("world_response") or {}
        if not w.get("ok"):
            failed[op] += 1
            continue
        a = json.loads(f.get("arguments") or "{}")
        r = w.get("result") or {}
        src = r.get("source_reference")
        event = dict(step=step, member=actor, op=op, source=src)
        if op in READ:
            if src:
                seen[actor, json.dumps(src, sort_keys=True), op, json.dumps(a, sort_keys=True)] += 1
            probe = dict(
                step=step, op=op, path=a.get("path", a.get("path_prefix")), query=a.get("text")
            )
            if actor not in first_peer:
                probes[actor].append(probe)
            continue
        if op in ("run_tests", "run_patch_review_tests"):
            target = (r.get("selection_normalization") or {}).get("executed") or a.get("selection")
            event.update(
                executed=r.get("executed"),
                passed=r.get("passed"),
                counts=r.get("counts"),
                target=target,
                comparison=(r.get("public_repair_evidence") or {}).get("observed_counts"),
            )
            if r.get("executed") and src and src.get("version_id") and src.get("object_id"):
                tested.add(actor)
                if target:
                    targets.add(json.dumps(target, sort_keys=True))
        elif op in SHARE:
            event.update(
                {
                    k: r[k]
                    for k in ("patch_id", "recipient", "submitted", "message_sequence", "adopted")
                    if k in r
                }
            )
            if op in ("send_message", "handoff_patch"):
                recipient = r.get("recipient") or a.get("recipient")
                if recipient:
                    first_peer.setdefault(recipient, step)
                    if op == "send_message" and len(a.get("body", "")) >= 55:
                        sent.append((event, recipient, a["body"][:55]))
        elif r.get("operation") and r.get("paths"):
            event["paths"] = r["paths"]
            changed[actor].update(r["paths"])
        else:
            continue
        events.append(event)
    wires = defaultdict(Counter)
    for f in sorted((ep / "api").glob("*/request.json")):
        p = read(f)["payload"]
        wire, actor = p["wire"], p["member_id"]
        if not wire.get("tools"):
            continue
        system = wire["messages"][0]["content"]
        by_actor = wires[actor]
        by_actor["worker_requests"] += 1
        by_actor["role_prompt"] += int("Active duties for " + actor in system)
        by_actor["v305_supplement"] += int("At the start of your own work" in system)
        by_actor["context_card"] += int(
            any(
                "early_independent_inspection" in str(m.get("content"))
                for m in wire["messages"]
                if m["role"] == "user"
            )
        )
        for event, recipient, prefix in sent:
            if actor == recipient:
                event["message_prefix_sha256"] = hashlib.sha256(prefix.encode()).hexdigest()
                count = sum(
                    prefix in str(m["content"]) for m in wire["messages"] if m["role"] == "user"
                )
                event["recipient_user_requests_with_prefix"] = event.get(
                    "recipient_user_requests_with_prefix", 0
                ) + bool(count)
    return dict(
        outgoing=dict(wires),
        testers=sorted(tested),
        q=len(tested),
        selections=len(targets),
        edits={k: sorted(v) for k, v in changed.items()},
        events=events,
        first_addressed_send=first_peer,
        probes_before_send=dict(probes),
        repeated_same_member_source_read_calls=sum(v - 1 for v in seen.values()),
        unsuccessful_world_responses=dict(failed),
    )


def report(stage):
    name = "osa-role-" + stage + "-v306"
    d = summarize(name, stage)
    groups = defaultdict(dict)
    for r in d["rows"]:
        if r["status"] != "closed":
            raise ValueError((r["task"], r["arm"], r["status"]))
        root = ROOT / r["source"]
        if stage == "window":
            graph = read(DEST.with_name(name) / "graphs" / (r["task"] + ".json"))
            if read(root / "opening.json")["graph"] != graph:
                raise ValueError("opening mismatch")
        r.update(trace(root / "episode"))
        if stage == "full":
            from report_autonomous_v305 import matrix

            r["opening_status"] = read(root / "opening.json").get("status")
            r["dimensions"] = matrix(root / "episode") if r["arm"] == "F0+" else []
        else:
            for counts in r["outgoing"].values():
                assert counts["role_prompt"] == counts["worker_requests"] * (r["arm"] in "BD")
                assert counts["context_card"] == counts["worker_requests"] * (r["arm"] in "CD")
        groups[r["task"]][r["arm"]] = r["q"]
        print(r["task"], r["arm"], r["new_tokens"], r["q"], r["edits"], r["termination"], r["code"])
    if stage == "window":
        d["effects"] = {}
        for iid, group in groups.items():
            a, b, c, e = (group[x] for x in "ABCD")
            d["effects"][iid] = dict(
                prompt=(b + e - a - c) / 2, context=(c + e - a - b) / 2, interaction=e - b - c + a
            )
    d["stage_nanoyuan"] = sum(r["nanoyuan"] for r in d["rows"])
    d["stage_tokens"] = sum(r["new_tokens"] for r in d["rows"])
    print(d.get("effects"), d["stage_nanoyuan"] / 1e9, d["stage_tokens"])
    for k in ("cumulative_settled", "cumulative_pending"):
        d.pop(k)
    (DEST / (stage + "-results.json")).write_text(
        json.dumps(d, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    import sys

    report(sys.argv[1])
