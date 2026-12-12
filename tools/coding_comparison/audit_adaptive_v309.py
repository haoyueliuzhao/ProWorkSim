"""Read-only input and decision joins. Earned deliveries, not intervention frequency, are primary."""

from collections import Counter, defaultdict
import fcntl
import json
import sqlite3
import sys

from report_v303 import ROOT, read, summarize
from audit_v308 import stream
from final_audit_v308 import usage, chronology, signature

V = "osa-adaptive-v309"
DEST = ROOT / "artifacts" / V
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
P = read(DEST / "protocol.json")
K, INITIAL, D = P["arms"]


def contrast(x, y):
    return [
        int(x or False) - int(y if y is not None else True),
        int(x if x is not None else True) - int(y or False),
    ]


def inspect_branch(row, records, final):
    arm, iid = row["arm"], row["task"]
    ep = ROOT / row["source"] / "episode"
    opening = read(DEST / "openings" / (iid + ".json"))
    paid = usage(records.values())
    actual = read(ep / "opening-contract.json")
    flags = []
    if (
        actual
        and arm != K
        and (
            actual["plan"] != opening["graph_hash"] or actual["logical_tokens"] != opening["tokens"]
        )
    ):
        flags.append("wrong shared opening")
    if actual and arm == K and (actual["opening"] != "fixed" or actual["logical_tokens"]):
        flags.append("wrong fixed opening")
    history = {
        e["opportunity"]: e
        for e in stream(ep / "graph-history.jsonl")
        if e.get("reason") == "worker"
    }
    initial = (
        {q["owner"]: q["product"] for q in opening.get("graph", {}).get("packages", [])}
        if arm != K
        else {}
    )
    dec = []
    private = [(opening.get("selection") or {}).get("audit_reason", "")]
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        z = read(f)
        s = read(f.parent / "state.json")
        trig = s["project_graph"]["trigger"]
        trace = read(f.parent / "assessment.json") or []
        private.extend(x.get("reply", {}).get("audit_reason", "") for x in trace)
        if arm != D or trig.get("type") != "organization_fit":
            flags.append("unexpected decision")
        if z["status"] in ("KEEP", "ABSTAIN") and (
            z.get("completed") or z["version_before"] != z["version_after"]
        ):
            flags.append("non-silent no-op")
        key = read(f.parent / "proposal.json").get("choice")
        item = s["candidates"].get(key, {})
        dec.append(
            dict(
                step=z["opportunity"],
                before=z.get("version_before"),
                after=z.get("version_after"),
                before_graph_refs=history.get(z["opportunity"], {}).get("refs"),
                initial_product_of_producer=initial.get(item.get("producer")),
                public_receipts=[u["id"] for u in trig.get("coordination", {}).get("latest", [])],
                assessment_context=trig.get("workload"),
                review_trigger=read(f.parent / "proposal.json").get("reevaluate"),
                id=s["decision_key"],
                signals=trig["possible_gaps"],
                candidate=key,
                proposed=bool(item),
                status=z["status"],
                applied=z["status"] == "CHANGE"
                and z.get("version_before") != z.get("version_after"),
                operations=z.get("completed", []),
                dimensions=sorted({o["dimension"] for o in z.get("completed", [])}),
                producer=item.get("producer"),
                consumer=item.get("consumer"),
                expected=item.get("artifact"),
                error=z.get("error"),
                fallback=z.get("fallback_stage"),
                tokens=z["tokens"],
                review=None,
            )
        )
    requests = defaultdict(list)
    seen = set()
    first = {}
    signer = []
    for channel in ["api", "osa-api"]:
        for f in (ep / channel).glob("*/request.json"):
            x = read(f)
            rid = x["physical_id"]
            rec = records.get(rid)
            if not rec or rec["status"] != "settled":
                continue
            if rid in seen:
                raise ValueError("duplicated request")
            seen.add(rid)
            w = x["payload"]["wire"]
            who = x["payload"]["member_id"]
            if channel == "osa-api":
                if arm != D or w["messages"][0]["content"] != P["prompts"]["mid"]:
                    flags.append("unexpected strategist")
                spec = w["tools"][0]["function"]
                if spec["name"] != "activate_organization" or set(
                    spec["parameters"]["properties"]
                ) != {"choice", "gap", "review", "audit_reason"}:
                    flags.append("nonorganizational output")
                who = "OSA"
            elif not w.get("tools"):
                who = "summary"
            else:
                body = w["messages"][-1]["content"]
                header, payload = body.split("\n", 1)
                card = json.loads(payload)
                if (
                    header != P["prompts"]["view"]
                    or P["prompts"]["worker"] not in w["messages"][0]["content"]
                ):
                    flags.append("wrong worker template")
                if "optional_technical_guidance" in card or any(
                    s
                    and len(s) > 20
                    and any(
                        s in (msg.get("content") or "")
                        for msg in w["messages"]
                        if msg["role"] == "user" and isinstance(msg.get("content"), str)
                    )
                    for s in private
                ):
                    flags.append("technical or audit leakage")
                summary = card["public_behavior_summary"]
                if summary["public_scope"] != P["behavior_scope"][iid]:
                    flags.append("wrong public scope")
                if who == "member_001":
                    signer.append((x["time"], summary["source"]))
                if who not in first or x["time"] < first[who]["time"]:
                    first[who] = dict(
                        time=x["time"],
                        request=str(f.relative_to(ROOT)),
                        tools=signature([t["function"]["name"] for t in w["tools"]]),
                        role=signature(w["messages"][0]["content"]),
                    )
            requests[who].append(rec)
    if final and seen != {k for k, v in records.items() if v["status"] == "settled"}:
        flags.append("unmatched charge")
    if arm != D and (dec or "OSA" in requests):
        flags.append("unplanned replanning")
    logical = paid.get("tokens", 0) + (opening.get("tokens", 0) if arm != K and actual else 0)
    if logical > P["team_tokens"]:
        flags.append("over budget")
    coverage = {}
    end = read(ep.parent / "endpoints.json")
    ref = end.get("code", {}).get("source_reference")
    if ref:
        matching = [r for r in stream(ep / "verification.jsonl") if r["summary"]["source"] == ref]
        coverage = dict(
            locked_source=ref,
            matching=bool(matching),
            latest=matching[-1] if matching else None,
            signer_last_seen_same=bool(signer and max(signer, key=lambda x: x[0])[1] == ref),
        )
    result = dict(
        provider=paid,
        logical_with_opening=logical,
        opening_hash=actual.get("plan"),
        first=first,
        by_part={k: usage(v) for k, v in requests.items()},
        decisions=dec,
        flags=sorted(set(flags)),
        coverage=coverage,
    )
    if final and row["status"] == "closed":
        work = chronology(ep)
        orders = {x["assignment_id"]: x for x in read(ep / "assignment-ledger.json") or []}
        tests = [e for e in work if "passed" in e]
        sent = [e for e in work if e["tool"] == "send_message"]
        same = [e["at"] for e in tests if e["source"] == ref and ref]
        repeated = Counter(signature([e["who"], e["selection"], e["source"]]) for e in tests)
        for d in dec:
            evidence = orders.get(d["id"], {})
            future = [
                e
                for t, e in sorted(history.items())
                if d["applied"]
                and d["producer"]
                and t > d["step"]
                and (e["evidence"].get("details") or {}).get("member") == d["producer"]
            ]
            d.update(
                first_producer_opportunity=next((e["opportunity"] for e in future), None),
                first_producer_action=next(
                    (e["evidence"]["details"].get("action") for e in future), None
                ),
                order={
                    k: evidence[k]
                    for k in [
                        "work_package_ids",
                        "native_products",
                        "artifacts",
                        "administrative_change",
                        "addressed_findings",
                        "released_at",
                    ]
                    if k in evidence
                },
                later_producer_events=[
                    a["at"] for a in work if a["who"] == d["producer"] and a["at"] > d["step"]
                ],
            )
        result.update(
            timeline=work,
            exact_query_overlap_review="same query alone is not redundant work",
            paired_knowledge_review="Review each candidate against prior owner knowledge and retrieve the supporting source before attributing value",
            same_source_tests=same,
            same_actor_source_selection_repeats=sum(n - 1 for n in repeated.values()),
            sent=len(sent),
            matched=sum(x.get("presented") is not None for x in sent),
            valid_novel_findings=None,
            review="Timing, receipts and adoption links are for review; no causal or novelty credit assigned automatically.",
        )
    return result


def audit(final=False):
    data = summarize(V, "organization_fit")
    with sqlite3.connect((ROOT / P["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        ledger = list(db.execute("select * from calls where arm like ?", (V + "-%",)))
    rows = data["rows"]
    data["opening"] = usage([x for x in ledger if x["arm"] == V + "-shared-opening"])
    data["batch"] = usage(ledger)
    for row in rows:
        if row["status"] != "closed":
            row.update(diagnostic_only=[row["code"], row["delivery"]], code=None, delivery=None)
        sub = {
            x["id"]: x
            for x in ledger
            if x["arm"] == V + "-" + row["arm"] and x["task"] == row["task"]
        }
        try:
            row.update(inspect_branch(row, sub, final))
        except (ValueError, KeyError, TypeError, IndexError, OSError, AssertionError) as e:
            row.update(flags=[repr(e)[:260]])
    errors = [(r["task"], r["arm"], r["flags"]) for r in rows if r["flags"]]
    idx = {(r["task"], r["arm"]): r for r in rows}
    for t in P["pilot"]:
        x, y = idx[t, INITIAL], idx[t, D]
        if (
            x.get("opening_hash")
            and y.get("opening_hash")
            and x["opening_hash"] != y["opening_hash"]
        ):
            errors.append((t, "pair", "different openings"))
        for actor in set(x.get("first", {})) & set(y.get("first", {})):
            if x["first"][actor]["tools"] != y["first"][actor]["tools"]:
                errors.append((t, actor, "different first tool sets; check graph timing"))
    data["errors"] = errors
    data["by_arm"] = {}
    for arm in P["arms"]:
        group = [r for r in rows if r["arm"] == arm]
        ds = [d for r in group for d in r.get("decisions", [])]
        cost = sum(r["nanoyuan"] for r in group) + (
            data["opening"].get("nanoyuan", 0) if arm != K else 0
        )
        delivered = sum(r["delivery"] is True for r in group)
        data["by_arm"][arm] = dict(
            started=sum(r["status"] != "not_started" for r in group),
            closed=sum(r["status"] == "closed" for r in group),
            code=sum(r["code"] is True for r in group),
            correct_delivery=delivered,
            unknown=sum(r["delivery"] is None for r in group),
            technical=sum(r["status"] == "technical_unknown" for r in group),
            decisions=Counter(d["status"] for d in ds),
            activated=sum(d["applied"] for d in ds),
            proposed=sum(d["proposed"] for d in ds),
            dimensions=Counter(k for d in ds if d["applied"] for k in d["dimensions"]),
            logical_tokens=sum(r.get("logical_with_opening", 0) for r in group),
            completed_average_tokens=(
                sum(r["logical_with_opening"] for r in group if r["status"] == "closed")
                / sum(r["status"] == "closed" for r in group)
            )
            if any(r["status"] == "closed" for r in group)
            and all("logical_with_opening" in r for r in group if r["status"] == "closed")
            else None,
            physical_worker_and_strategy_tokens=sum(r["new_tokens"] for r in group),
            cost_with_opening=cost / 1e9,
            cost_per_confirmed_delivery=cost / 1e9 / delivered if delivered else None,
        )
    data["paired"] = {}
    for metric in ["code", "delivery"]:
        for x, y in [(D, INITIAL), (INITIAL, K), (D, K)]:
            diff = {t: contrast(idx[t, x][metric], idx[t, y][metric]) for t in P["pilot"]}
            data["paired"][metric + " " + x + " minus " + y] = dict(
                tasks=diff, bounds=[sum(a) / len(diff) for a in zip(*diff.values())]
            )
    return data


if __name__ == "__main__":
    final = "after-queue" in sys.argv
    if final:
        with (ROOT / P["ledger"]).with_name("queue.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            if not (DEST / "queue.json").exists():
                raise ValueError("Queue interrupted")
    res = audit(final)
    path = (DEST if final else GEN) / "audit.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
    print(res["by_arm"], res["errors"])
