"""Join the v307 provider receipts, visible prompt factors and actual public work."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
import sqlite3
import fcntl
from report_v303 import ROOT, read, summarize
from audit_v306 import metrics, tally, requests

V = "osa-fixed-v307"
DEST = ROOT / "artifacts" / V
PLAN = read(DEST / "protocol.json")
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
LOOKUP = {"read_file", "search_file", "search_repository", "list_files"}
TEST = {"run_tests", "run_patch_review_tests"}
EDIT = {"replace_file", "write_file", "create_file", "delete_file", "rename_file"}


def signature(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def wires(ep, arm):
    rows = []
    for f in (ep / "api").glob("*/request.json"):
        z = read(f)
        wire = z["payload"]["wire"]
        if not wire.get("tools"):
            continue
        actor = z["payload"]["member_id"]
        msgs = wire["messages"]
        prompt = msgs[0]["content"]
        role = "Active duties for " + actor in prompt
        context = msgs[-1]["content"].startswith(PLAN["prompts"]["view"])
        if not (
            PLAN["prompts"]["common"] in prompt
            and role == (arm in "BD")
            and context == (arm in "CD")
        ):
            raise ValueError(f"Unmatched worker factors: {f}")
        rows.append(
            dict(
                actor=actor,
                request=str(f.relative_to(ROOT)),
                time=z["time"],
                tools=signature(wire["tools"]),
                role=role,
                context=context,
            )
        )
    return sorted(rows, key=lambda v: v["time"])


def initial():
    out = []
    for row in PLAN["rows"]:
        iid = row["instance_id"]
        tools = defaultdict(set)
        for arm in PLAN["arms"]:
            ep = GEN / arm / iid / "episode"
            opening = read(ep / "opening-contract.json")
            assert opening["plan"] == row["graph_sha256"] and not list(
                (ep / "decisions").glob("*/decision.json")
            )
            first = {}
            for w in wires(ep, arm):
                first.setdefault(w["actor"], w)
            for a, w in first.items():
                tools[a].add(w["tools"])
            if len(first) != 2:
                raise ValueError(f"Waiting for {arm} {iid}")
            out.append(dict(arm=arm, task=iid, graph=opening["plan"], first=first))
        assert all(len(t) == 1 for t in tools.values())
    (DEST / "live-inputs.json").write_text(json.dumps(out, indent=2) + "\n")


def events(ep, bill):
    by_id = {
        read(ROOT / x["raw_request"]).get("physical_id"): x for x in bill if x["part"] != "summary"
    }
    tokens = {
        read((ROOT / x["raw_request"]).parent / "http_response.raw")["id"]: x["total"]
        for x in by_id.values()
    }
    charged = set()
    calls = {}
    seen = {}
    same = []
    overlaps = []
    ops = []
    outbound = []
    first = {}
    with (ep / "runtime/experience.jsonl").open() as src:
        for line in src:
            m = json.loads(line)
            p = m["payload"]
            if m["kind"] == "model_response":
                for c in p["response"].get("choices", []):
                    for t in c["message"].get("tool_calls") or []:
                        calls[p["call_id"], t["id"]] = (p["service_completion_id"], t["function"])
            if m["kind"] != "model_tool_result":
                continue
            rid, fn = calls[p["call_id"], p["model_tool_call_id"]]
            op = fn["name"]
            args = json.loads(fn["arguments"])
            who = m["worker_id"]
            w = p.get("world_response") or {}
            result = w.get("result") or {}
            ref = result.get("source_reference") or {}
            source = (ref.get("object_id"), ref.get("version_id"))
            n = len(ops) + 1
            entry = dict(
                step=n,
                event=m["sequence"],
                member=who,
                tool=op,
                ok=w.get("ok"),
                source=ref,
                path=args.get("path") or args.get("path_prefix"),
                paths=result.get("paths"),
                patch=result.get("patch_id") or args.get("patch_id"),
                cost_tokens=tokens.get(rid),
            )
            if not w.get("ok"):
                entry["reason"] = str((w.get("error") or {}).get("message", ""))[:200]
            elif op in LOOKUP | TEST:
                selection = args
                if op in TEST:
                    selection = (result.get("selection_normalization") or {}).get(
                        "executed"
                    ) or args.get("selection")
                    entry.update(
                        executed=result.get("executed"),
                        passed=result.get("passed"),
                        selection=selection,
                        counts=result.get("counts"),
                    )
                else:
                    first.setdefault(who, n)
                    entry["query"] = args.get("text")
                if all(source) and selection and (op in LOOKUP or entry.get("executed")):
                    k = (op, signature(selection))
                    if (who, source, k) in seen:
                        same.append([seen[who, source, k], n])
                        if rid in tokens:
                            charged.add(rid)
                    for other in ("member_001", "member_002"):
                        if who != other and (other, k) in seen:
                            overlaps.append([seen[other, k], n])
                    seen[who, source, k] = n
                    seen[who, k] = n
            elif op == "send_message":
                body = args.get("body", "")
                entry.update(
                    recipient=args.get("recipient"),
                    message_sequence=result.get("message_sequence"),
                    body_sha256=signature(body),
                )
                if body and entry["recipient"]:
                    outbound.append((entry, body))
            elif op == "handoff_patch":
                entry.update(
                    channel=(result.get("channel_request") or {}).get("status"),
                    handoff_sequence=result.get("handoff_sequence"),
                )
            ops.append(entry)
    # An exact matching message is evidence of presentation, never of adoption.
    for w in wires(ep, ep.parent.parent.name):
        z = read(ROOT / w["request"])
        texts = [
            m.get("content") or "" for m in z["payload"]["wire"]["messages"] if m["role"] == "user"
        ]
        for entry, body in outbound:
            if w["actor"] != entry["recipient"] or "first_visible" in entry:
                continue
            encoded = json.dumps(body, ensure_ascii=False)[1:-1]
            if any((body in t or encoded in t) for t in texts if isinstance(t, str)):
                entry["first_visible"] = w["request"]
                entry["first_visible_time"] = w["time"]
    written = {
        a: sorted(
            {
                p
                for e in ops
                if e["tool"] in EDIT and e["ok"] and e["member"] == a
                for p in (e["paths"] or [e["path"]])
                if p
            }
        )
        for a in ("member_001", "member_002")
    }
    return dict(
        first_probe=first,
        actions=ops,
        matched_read_or_test=same,
        request_tokens_for_matched_actions=sum(tokens[x] for x in charged),
        cross_actor_same_query_only=overlaps,
        edited_by_both=sorted(set(written["member_001"]) & set(written["member_002"])),
        writes=written,
        tool_receipts=dict(Counter(e["tool"] for e in ops)),
        integrated_by_signer=[
            e["step"]
            for e in ops
            if e["tool"] == "integrate_patch" and e["ok"] and e["member"] == "member_001"
        ],
    )


def main():
    d = summarize(V, "full")
    with sqlite3.connect((ROOT / PLAN["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        ledger = {
            r["id"]: r
            for r in db.execute(
                "select * from calls where arm like ? and status='settled'", (V + "-%",)
            )
        }
    seen = set()
    for row in d["rows"]:
        root = ROOT / row["source"]
        if row["status"] != "closed":
            continue
        bill = list(requests(root, dict(task=row["task"], arm=row["arm"]), ledger, seen))
        assert metrics(bill)["total"] == row["new_tokens"]
        row.update(
            by_actor=tally(bill, "part"),
            by_category=tally(bill, "category"),
            work=events(root / "episode", bill),
            review="pending content audit",
        )
    d["v307_settled_nanoyuan"] = sum(r["amount"] for r in ledger.values())
    d["complete"] = all(
        r["status"] == "closed" and type(r["code"]) is bool and type(r["delivery"]) is bool
        for r in d["rows"]
    )
    d["arm_summary"] = {}
    for arm in PLAN["arms"]:
        group = [r for r in d["rows"] if r["arm"] == arm]
        d["arm_summary"][arm] = dict(
            planned=len(group),
            code_pass=sum(r["code"] is True for r in group),
            delivery_pass=sum(r["delivery"] is True for r in group),
            code_unknown=sum(r["code"] is None for r in group),
            delivery_unknown=sum(r["delivery"] is None for r in group),
            tokens=sum(r["new_tokens"] for r in group),
            nanoyuan=sum(r["nanoyuan"] for r in group),
        )
    d["paired_effects"] = {}
    for task in PLAN["pilot"]:
        group = {r["arm"]: r for r in d["rows"] if r["task"] == task}
        for k in ["new_tokens", "code", "delivery"]:
            if all(r["status"] == "closed" and r[k] is not None for r in group.values()):
                a, b, c, e = [group[x][k] for x in "ABCD"]
                d["paired_effects"].setdefault(task, {})[k] = dict(
                    prompt=(b + e - a - c) / 2,
                    context=(c + e - a - b) / 2,
                    interaction=e - b - c + a,
                )
    if d["complete"]:
        assert seen == set(ledger)
    target = (DEST if d["complete"] else GEN) / "results.json"
    target.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    print(target, len(seen), d["v307_settled_nanoyuan"] / 1e9)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["after-queue"]:
        # Wait on the existing coordinator's lock, without polling the server or making calls.
        lock = (ROOT / PLAN["ledger"]).parent / "queue.lock"
        with lock.open("r") as f:
            fcntl.flock(f, fcntl.LOCK_SH)
            if not (DEST / "queue.json").exists():
                raise RuntimeError("Queue exited without its final record")
        main()
    elif sys.argv[1:] == ["initial"]:
        initial()
    else:
        main()
